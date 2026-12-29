"""Write the job tables into README.md, between the markers."""
import re
from datetime import date

from .classify import INDIA

START, END = "<!-- jobs:start -->", "<!-- jobs:end -->"
CITY = {"bangalore": "Bengaluru", "gurgaon": "Gurugram", "trivandrum": "Thiruvananthapuram", "gift city": "GIFT City"}


def places(locations):
    names = []
    for m in INDIA.finditer(" ; ".join(locations)):
        n = m.group(0).lower()
        if n not in ("india", "ind"):
            names.append(CITY.get(n, n.title()))
    names = list(dict.fromkeys(names))
    if not names:
        return "Remote, India" if re.search("remote", " ".join(locations), re.I) else "India"
    return ", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "")


def cell(s):
    return re.sub(r"\s+", " ", s).replace("|", "\\|").replace("<", "&lt;").strip()


def table(jobs):
    rows = ["| Company | Role | Field | Location | Posted | Closes |", "|---|---|---|---|---|---|"]
    for j in sorted(jobs, key=lambda j: (j.get("posted") or j["first_seen"], j["first_seen"], j["company"]), reverse=True):
        title = cell(j["title"]).replace("[", "(").replace("]", ")")
        rows.append(f"| **{cell(j['company'])}** | [{title}]({j['url']}){' 🎓' if j.get('phd') else ''} | {j['field']} "
                    f"| {places(j['locations'])} | {j.get('posted') or j['first_seen']} | {j.get('deadline') or ''} |")
    return "\n".join(rows)


def render(jobs, companies, failed):
    today = date.today().isoformat()
    jobs = [j for j in jobs if not (j.get("deadline") and j["deadline"] < today)]
    by = {k: [j for j in jobs if j["level"] == k] for k in ("newgrad", "intern", "unstated")}
    parts = [f"**{len(by['newgrad'])} new grad / entry-level** and **{len(by['intern'])} internship** openings "
             f"across {companies} companies. Last changed {today}.",
             "🎓 = asks for a PhD (completed or in progress). *Closes* is blank when the company gives no date."]
    if failed:
        parts.append(f"Could not be checked in the latest run, so their rows may be out of date: {', '.join(sorted(failed))}.")
    parts += ["## New grad / entry level", "Titled as new grad or level 1, or asking for at most one year of experience.",
              table(by["newgrad"]), "## Internships", table(by["intern"]), "## Experience not stated",
              "The title is not senior and the posting gives no number of years. Some suit new grads, many do not: read before applying.",
              f"<details><summary>Show {len(by['unstated'])} roles</summary>\n\n{table(by['unstated'])}\n\n</details>"]
    return "\n\n".join(parts)


def update_readme(path, body):
    text = path.read_text()
    head, rest = text.split(START)
    path.write_text(f"{head}{START}\n{body}\n{END}{rest.split(END)[1]}")
