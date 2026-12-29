"""python -m tracker [--only NAME ...] [--dry-run]"""
import argparse
import html
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import requests
import yaml

from . import classify, sources
from .render import render, update_readme

ROOT = Path(__file__).resolve().parent.parent
JOBS, CACHE = ROOT / "data/jobs.json", ROOT / "data/cache.json"
DETAILS_PER_RUN = 250  # per company; a longer backlog continues in the next run
MISSES_TO_CLOSE = 2  # a posting must be absent from this many successful checks before it is removed


def load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def save(path, data):
    path.write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n")


def check(company, platform, spec, cache):
    """Return (matching jobs, facts to cache, number of India postings, number of descriptions that failed)."""
    postings = sources.fetch(platform, spec)
    todo = [p for p in postings if p["title"] is None or classify.maybe_relevant(p["title"])]
    unread = [p for p in todo if "text" not in p and f"{company}:{p['id']}" not in cache]
    later = {p["id"] for p in unread[DETAILS_PER_RUN:]}
    todo = [p for p in todo if p["id"] not in later]
    broken = []

    def examine(p):
        key = f"{company}:{p['id']}"
        if "text" in p:
            f = classify.facts(p["text"])
        elif key in cache:
            f = cache[key]
        else:
            try:
                d = p["detail"]()
            except Exception as e:  # one bad posting must not lose the rest; it is retried next run
                broken.append(f"{p['title']}: {type(e).__name__}")
                return key, None, None
            f = d if d.get("skip") else classify.facts(d.get("text")) | {
                k: d[k] for k in ("title", "posted", "deadline", "locations") if d.get(k)}
        if f.get("skip"):
            return key, f, None
        p = p | {"title": f.get("title") or p["title"]}
        field = classify.field_of(p["title"], p.get("dept"))
        if not field and classify.GENERIC.match(p["title"]) and f.get("software") and not classify.OFF_TOPIC.search(p.get("dept") or ""):
            field = "SWE"
        level = field and classify.level_of(p["title"], f)
        if not level:
            return key, f, None
        job = dict(company=company, title=p["title"].strip(), url=p["url"], field=field, level=level,
                   locations=f.get("locations") or p["locations"], posted=p.get("posted") or f.get("posted"),
                   deadline=p.get("deadline") or f.get("deadline"), phd=classify.is_phd(p["title"]))
        return key, f, {k: v for k, v in job.items() if v}

    results = sources.pmap(examine, todo)
    facts = {k: f for (k, f, _), p in zip(results, todo) if f is not None and "text" not in p}
    return {k: j for k, _, j in results if j}, facts, len(postings), broken, len(later)


def notify(jobs):
    """Telegram message for newly found roles. Does nothing unless both variables are set."""
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    jobs = [j for j in jobs if j["level"] != "unstated"]
    if not (token and chat and jobs):
        return
    lines = [f"• <b>{html.escape(j['company'])}</b>: <a href=\"{html.escape(j['url'])}\">{html.escape(j['title'])}</a>"
             + (f" (closes {j['deadline']})" if j.get("deadline") else "") for j in jobs]
    for i in range(0, len(lines), 15):
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=30, json={
            "chat_id": chat, "text": "\n".join(lines[i:i + 15]), "parse_mode": "HTML", "disable_web_page_preview": True})
        if not r.ok:  # the URL holds the token, so never print it
            print(f"Telegram refused the message: HTTP {r.status_code}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(prog="tracker")
    ap.add_argument("--only", nargs="+", metavar="NAME", help="check just these companies")
    ap.add_argument("--dry-run", action="store_true", help="print matches, write nothing")
    args = ap.parse_args()

    config = yaml.safe_load((ROOT / "companies.yml").read_text())
    companies = [(n, p, str(s)) for p, entries in config.items() for n, s in entries.items()]
    names = {c[0] for c in companies}
    if args.only:
        if unknown := set(args.only) - names:
            sys.exit(f"Not in companies.yml: {', '.join(sorted(unknown))}")
        companies = [c for c in companies if c[0] in args.only]

    old, cache, today = load(JOBS), load(CACHE), date.today().isoformat()
    jobs = {k: j for k, j in old.items() if j["company"] in names}
    first_run, new, failed = not old, [], []

    def run(c):
        t = time.time()
        try:
            return c, check(*c, cache), time.time() - t
        except Exception as e:
            return c, e, time.time() - t

    with ThreadPoolExecutor(24) as ex:
        for (name, *_), res, took in ex.map(run, companies):
            if isinstance(res, Exception):
                failed.append(name)
                print(f"FAILED {name}: {type(res).__name__}: {str(res)[:150]}", file=sys.stderr)
                continue
            found, facts, total, broken, later = res
            print(f"{name}: {total} listed, {len(found)} match ({took:.0f}s)"
                  + (f"; {later} more to read next run" if later else "")
                  + (f"; {len(broken)} descriptions failed, e.g. {broken[0]}" if broken else ""))
            cache = {k: v for k, v in cache.items() if not k.startswith(name + ":")} | facts
            for k, j in found.items():
                if k not in jobs:
                    new.append(j)
                jobs[k] = j | {"first_seen": jobs.get(k, {}).get("first_seen", today)}
            for k in [k for k, j in jobs.items() if j["company"] == name and k not in found]:
                jobs[k] = jobs[k] | {"misses": jobs[k].get("misses", 0) + 1}
                if jobs[k]["misses"] >= MISSES_TO_CLOSE:
                    del jobs[k]

    print(f"\n{len(companies) - len(failed)}/{len(companies)} companies checked, {len(jobs)} open roles, {len(new)} new")
    if args.dry_run:
        for j in sorted(new, key=lambda j: (j["level"], j["company"])):
            print(f"  [{j['level']}/{j['field']}] {j['company']} | {j['title']} | {j.get('posted')} | {j['url']}")
        return
    if len(failed) > len(companies) / 2:
        sys.exit("More than half of the companies failed; keeping the previous data.")
    save(CACHE, cache)
    if jobs != old:
        save(JOBS, jobs)
        update_readme(ROOT / "README.md", render(jobs.values(), len(names), failed))
    if not first_run:
        notify(new)


if __name__ == "__main__":
    main()
