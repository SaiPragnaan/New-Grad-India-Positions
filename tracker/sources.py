"""One function per hiring platform. Each returns the company's India postings as a list of dicts:

id, title, url, locations, posted, deadline, dept, and either `text` (full description)
or `detail` (a function that fetches {text, title, posted, deadline, locations} for that one job, or
{"skip": True} when the job turns out not to be in India). `title` may be None until `detail` is read.
"""
import html
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import unquote, urlsplit

import requests

from .classify import in_india

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; india-newgrad-jobs/1.0)", "Accept": "application/json, text/html",
           "Accept-Encoding": "gzip, deflate"}  # some sites send zstd that requests cannot always decode
_local = threading.local()
_host_slots, _slots_lock = {}, threading.Lock()


def http(method, url, **kw):
    """Request with retries, honouring Retry-After, and never more than 4 at once per host."""
    host = urlsplit(url).netloc
    with _slots_lock:
        slot = _host_slots.setdefault(host, threading.Semaphore(4))
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
        _local.session.headers.update(HEADERS)
    for attempt in range(4):
        try:
            with slot:
                r = _local.session.request(method, url, timeout=30, **kw)
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
            continue
        if r.status_code not in (429, 500, 502, 503, 504) or attempt == 3:
            r.raise_for_status()
            return r
        wait = r.headers.get("Retry-After", "")
        time.sleep(min(int(wait) if wait.isdigit() else 2 ** (attempt + 1), 30))


def get(url, **params):
    return http("GET", url, params=params or None).json()


def day(value):
    """Any timestamp to YYYY-MM-DD."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, timezone.utc).date().isoformat()
    return str(value)[:10]


def pmap(fn, items):
    with ThreadPoolExecutor(4) as ex:
        return list(ex.map(fn, items))


def greenhouse(board):
    base = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs"
    out = []
    for j in get(base)["jobs"]:
        loc = j["location"]["name"]
        if not in_india(loc):
            continue

        def detail(id=j["id"]):
            d = get(f"{base}/{id}")
            return {"text": d.get("content"), "deadline": day(d.get("application_deadline"))}

        out.append(dict(id=str(j["id"]), title=j["title"], url=j["absolute_url"], locations=re.split(r"\s*[;|]\s*", loc),
                        posted=day(j.get("first_published") or j.get("updated_at")),
                        deadline=day(j.get("application_deadline")), detail=detail))
    return out


def lever(board):
    out = []
    for j in get(f"https://api.lever.co/v0/postings/{board}", mode="json"):
        c = j.get("categories") or {}
        locs = c.get("allLocations") or [c.get("location") or ""]
        if j.get("country") != "IN" and not any(map(in_india, locs)):
            continue
        text = "\n".join([j.get("description") or "", *(f"<p>{l['text']}</p>{l['content']}" for l in j.get("lists") or []),
                          j.get("additional") or ""])
        out.append(dict(id=j["id"], title=j["text"], url=j["hostedUrl"], locations=locs, posted=day(j.get("createdAt")),
                        dept=f"{c.get('department') or ''} {c.get('team') or ''}", text=text))
    return out


def ashby(board):
    out = []
    for j in get(f"https://api.ashbyhq.com/posting-api/job-board/{board}")["jobs"]:
        locs = [j.get("location") or ""] + [s.get("location") or "" for s in j.get("secondaryLocations") or []]
        country = ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry") or ""
        if j.get("isListed") is False or not (any(map(in_india, locs)) or in_india(country)):
            continue
        out.append(dict(id=j["id"], title=j["title"], url=j["jobUrl"], locations=locs, posted=day(j.get("publishedAt")),
                        dept=f"{j.get('department') or ''} {j.get('team') or ''}", text=j.get("descriptionHtml")))
    return out


def _india_facets(facets):
    """Workday filter ids that mean 'India': the country itself if offered, otherwise every Indian city."""
    country, cities = {}, {}

    def walk(values, param):
        for v in values or []:
            if "values" in v:
                walk(v["values"], v.get("facetParameter") or param)
            elif param:  # some sites give these filters meaningless names, so go by the value
                name = (v.get("descriptor") or "").strip()
                if name.lower() in ("india", "ind"):
                    country.setdefault(param, []).append(v["id"])
                elif in_india(name):
                    cities.setdefault(param, []).append(v["id"])

    walk(facets, None)
    chosen = country or cities
    return dict(sorted(chosen.items())[:1])  # filters on different parameters would be ANDed


def workday(spec):
    host, site = spec.split("/")
    tenant = host.split(".")[0]
    base = f"https://{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}"

    def page(offset, facets):
        return http("POST", base + "/jobs",
                    json={"appliedFacets": facets, "limit": 20, "offset": offset, "searchText": ""}).json()

    facets = _india_facets(page(0, {})["facets"])
    if not facets:
        return []
    first = page(0, facets)
    rows = first["jobPostings"] + [
        j for p in pmap(lambda o: page(o, facets), range(20, min(first["total"], 2000), 20)) for j in p["jobPostings"]]
    out = []
    for j in rows:
        if not j.get("externalPath"):
            continue

        def detail(path=j["externalPath"]):
            d = http("GET", base + path).json()["jobPostingInfo"]
            locs = [l for l in [d.get("location"), *(d.get("additionalLocations") or [])] if l]
            return {"text": d.get("jobDescription"), "posted": day(d.get("startDate")), "deadline": day(d.get("endDate")),
                    "locations": [l for l in locs if in_india(l)] or locs}

        out.append(dict(id=j["externalPath"].rsplit("_", 1)[-1], title=j["title"],
                        url=f"https://{host}.myworkdayjobs.com/{site}{j['externalPath']}",
                        locations=[j.get("locationsText") or "India"], detail=detail))
    return out


def eightfold(spec):
    host, domain = spec.split("/")

    def page(start):
        return get(f"https://{host}/api/pcsx/search", domain=domain, query="", location="India", start=start)["data"]

    first = page(0)
    step = len(first["positions"]) or 10
    rows = first["positions"] + [j for p in pmap(page, range(step, first["count"], step)) for j in p["positions"]]
    out = []
    for j in rows:
        locs = (j.get("locations") or []) + (j.get("standardizedLocations") or [])
        if not any(in_india(l) or l.endswith(", IN") for l in locs):
            continue

        def detail(id=j["id"]):
            return {"text": get(f"https://{host}/api/pcsx/position_details", position_id=id, domain=domain)["data"].get("jobDescription")}

        out.append(dict(id=str(j["id"]), title=j["name"], url=f"https://{host}{j['positionUrl']}", dept=j.get("department"),
                        locations=j.get("locations") or locs, posted=day(j.get("postedTs")), detail=detail))
    return out


def oracle(spec):
    host, site = spec.split("/")
    base = f"https://{host}/hcmRestApi/resources/latest/"

    def page(offset):
        return get(base + "recruitingCEJobRequisitions", onlyData="true", expand="requisitionList.secondaryLocations",
                   finder=f"findReqs;siteNumber={site},limit=25,offset={offset},keyword=India,sortBy=POSTING_DATES_DESC")["items"][0]

    first = page(0)
    rows = first["requisitionList"] + [
        j for p in pmap(page, range(25, min(first["TotalJobsCount"], 2000), 25)) for j in p["requisitionList"]]
    out = []
    for j in rows:
        locs = [j.get("PrimaryLocation") or ""] + [s.get("Name") or "" for s in j.get("secondaryLocations") or []]
        if j.get("PrimaryLocationCountry") != "IN" and not any(map(in_india, locs)):
            continue

        def detail(id=j["Id"]):
            d = get(base + "recruitingCEJobRequisitionDetails", onlyData="true", expand="all",
                    finder=f'ById;Id="{id}",siteNumber={site}')["items"][0]
            text = "\n".join(d.get(k) or "" for k in
                             ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr"))
            return {"text": text, "deadline": day(d.get("ExternalPostedEndDate"))}

        out.append(dict(id=str(j["Id"]), title=j["Title"], locations=locs, posted=day(j.get("PostedDate")), detail=detail,
                        dept=j.get("JobFamily"), url=f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{j['Id']}"))
    return out


def _posting(page):
    """The schema.org JobPosting that careers pages embed for search engines."""
    for block in re.findall(r"<script[^>]*ld(?:\+|&#x2B;|&#43;)json[^>]*>(.*?)</script>", page, re.S | re.I):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        for d in data if isinstance(data, list) else data.get("@graph", [data]):
            if d.get("@type") == "JobPosting":
                return d
    return None


# Quadeye labels every office, Chicago included, with country "IN".
ABROAD = re.compile(r"\b(chicago|new york|london|singapore|hong kong|romania|bucharest|amsterdam|dubai)\b", re.I)


def sitemap(url):
    """Sites that list their jobs in a sitemap for crawlers. The title is guessed from the link until the page is read."""
    def links(u, depth=0):
        body = http("GET", u).text
        found = [html.unescape(x) for x in re.findall(r"<loc>\s*(.*?)\s*</loc>", body)]
        if "<sitemapindex" in body and depth < 2:
            return [l for part in pmap(lambda x: links(x, depth + 1), found) for l in part]
        return found

    out = []
    for link in dict.fromkeys(links(url)):
        m = re.search(r"/(?:jobs?|job_details|JobDetail)/(.+?)/?$", link)
        if not m or not re.search(r"\d", m.group(1)):
            continue
        parts = m.group(1).split("/")
        slug = max((p for p in parts if re.search(r"[a-z]{3}", p, re.I) and not re.fullmatch(r"[a-z]*\d+", p, re.I)), key=len, default="")

        def detail(link=link):
            d = _posting(http("GET", link).text)
            if not d:
                raise ValueError("no job data in page")
            places = d.get("jobLocation") or []
            locs = []
            for p in places if isinstance(places, list) else [places]:
                a = p.get("address") or {}
                a = {"addressLocality": a} if isinstance(a, str) else a
                country = a.get("addressCountry") or ""
                country = country.get("name", "") if isinstance(country, dict) else country
                locs.append(", ".join(dict.fromkeys(filter(None, (
                    p.get("name"), a.get("addressLocality"), "India" if country == "IN" else country)))))
            locs = [l for l in locs if in_india(l) and not ABROAD.search(l)]
            if not locs:
                return {"skip": True}
            posted, deadline = day(d.get("datePosted")), day(d.get("validThrough"))
            if posted == datetime.now(timezone.utc).date().isoformat():
                # Some sites stamp every job with today's date and a closing date counted from it. Trust neither;
                # the date first seen is shown instead.
                posted = deadline = None
            return {"title": html.unescape(d["title"]), "locations": locs, "posted": posted,
                    "deadline": deadline,
                    "text": "\n".join(str(d.get(k) or "") for k in ("description", "responsibilities", "qualifications"))}

        out.append(dict(id=next(p for p in parts if re.search(r"\d", p) and (p != slug or len(parts) == 1)) if len(parts) > 1 else parts[0],
                        title=re.sub(r"[-_]+", " ", unquote(slug)) or None, url=link, locations=["India"], detail=detail))
    return out


def _smart_page(link):
    """Description, dates and country from a public jobs.smartrecruiters.com page."""
    page = http("GET", link, headers={"Accept": "text/html"}).text
    if page.lstrip().startswith("{"):  # the site's cache answers with JSON or HTML, whatever was asked for
        d = json.loads(page)
        if not in_india(d.get("jobAdLocation")):
            return {"skip": True}
        return {"text": "\n".join(s.get("text") or "" for s in d["content"]["sections"].values()),
                "posted": day(d.get("postedDate")), "locations": [d["jobAdLocation"]]}
    prop = lambda name: html.unescape(next(iter(re.findall(rf'itemprop="{name}"[^>]*content="([^"]*)"', page)), ""))
    country = prop("addressCountry")
    if country and country not in ("India", "IN", "in"):
        return {"skip": True}
    start = page.find('itemprop="description"')
    return {"text": page[start:] if start > 0 else page, "posted": day(prop("datePosted")),
            "locations": [", ".join(filter(None, (prop("addressLocality"), "India")))]}


def smartrecruiters(company):
    """The public careers page. (The separate API host asks robots to stay out, so it is not used.)"""
    base = f"https://careers.smartrecruiters.com/{company}"
    first = http("GET", base, params={"search": "India"}).text
    pages = int(next(iter(re.findall(r'data-groups-pages="(\d+)"', first)), 1))
    parts = [first] + pmap(lambda n: http("GET", base + "/api/groups", params={"search": "India", "page": n}).text, range(1, pages))
    jobs = {}

    def collect(chunk):
        found = re.findall(r'<a href="([^"]+)"[^>]*js-job-ad-link[^>]*>.*?<h4[^>]*>(.*?)</h4>', chunk, re.S)
        for link, title in found:
            link = html.unescape(link)
            jobs[link] = html.unescape(re.sub(r"<[^>]+>", "", title)).strip()
        return len(found)

    more = []
    for section in "".join(parts).split("<section")[1:]:
        collect(section)
        place = html.unescape(next(iter(re.findall(r'<h3 class="opening-title[^>]*>(.*?)</h3>', section)), ""))
        for value, kind in re.findall(r'data-value="([^"]*)"[^>]*data-type="([^"]*)"', section):
            if kind != "location" or in_india(place):
                more.append((value, kind))

    def rest(args):
        value, kind = args
        for n in range(50):
            if not collect(http("GET", base + "/api/more", params={
                    "type": kind, "value": unquote(value), "page": n, "search": "India"}).text):
                break

    pmap(rest, more)
    return [dict(id=re.search(r"/(\d+)", l).group(1), title=t, url=l, locations=["India"], detail=lambda l=l: _smart_page(l))
            for l, t in jobs.items()]


# ---------------------------------------------------------------- companies with their own careers site
def swiggy(_):
    return [dict(id=re.search(r"/(\d+)", j["u"]).group(1), title=j["t"], url=j["u"].split("?")[0], locations=[j.get("l") or "India"],
                 posted=day(j.get("d")), dept=j.get("b"), detail=lambda u=j["u"]: _smart_page(u))
            for j in get("https://careers.swiggy.in/api/jobs.json")["jobs"]]


def phonepe(_):
    return [dict(id=re.search(r"/(\d+)", j["applyUrl"]).group(1), title=j["title"], url=j["applyUrl"],
                 locations=[f"{j.get('location') or ''}, India"], dept=j.get("department"), detail=lambda u=j["applyUrl"]: _smart_page(u))
            for j in get("https://www.phonepe.com/apollo/job-postings/latest.json")["results"] if j.get("status") == "PUBLIC"]


def deshaw(_):
    page = http("GET", "https://www.deshawindia.com/careers").text
    data = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S).group(1))
    out = []
    # The page also carries "internalJobs", which the site does not show to the public; leave those alone.
    for j in data["props"]["pageProps"]["regularJobs"]:
        d, jd = j["data"], j["data"].get("jobDescription") or {}
        if not d.get("activeOnJobsListing"):
            continue
        out.append(dict(id=str(d["id"]), title=d["displayName"], url="https://www.deshawindia.com/careers/" + d["jobUrl"],
                        locations=[f"{o['name']}, India" for o in j.get("office") or []] or ["India"],
                        deadline=day(d.get("validToDate")), dept=" ".join(j.get("category") or []),
                        text="\n".join(str(v) for v in jd.values() if v)))
    return out


def atlassian(_):
    root = "https://www.atlassian.com"
    rows = re.findall(r'<a href="([^"]+)"[^>]*>([^<]*)</a></td><td[^>]*>(.*?)</td>', http("GET", root + "/company/careers/all-jobs").text)
    if not rows:
        raise ValueError("Atlassian careers page layout changed")
    return [dict(id=re.search(r"\d+", h).group(0), title=html.unescape(t), url=h if h.startswith("http") else root + h,
                 locations=[html.unescape(l)], detail=lambda h=h: {"text": http("GET", h if h.startswith("http") else root + h).text})
            for h, t, l in rows if in_india(l) and re.search(r"\d", h)]


def google(_):
    """robots.txt forbids result paging, so run several narrow searches and read only the first page of each."""
    levels = ("EARLY", "INTERN_AND_APPRENTICE")
    queries = ("", "software engineer", "machine learning", "research", "data", "student researcher", "graduate", "infrastructure")
    url = "https://www.google.com/about/careers/applications/jobs/results/"

    def search(args):
        level, q = args
        params = {"location": "India", "target_level": level, "sort_by": "date", **({"q": q} if q else {})}
        page = http("GET", url, params=params).text
        m = re.search(r"AF_initDataCallback\(\{key: 'ds:1'.*?data:(.*?), sideChannel", page, re.S)
        if not m:
            raise ValueError("Google careers page layout changed")
        return json.loads(m.group(1))[0] or []

    found = {j[0]: j for rows in pmap(search, [(l, q) for l in levels for q in queries]) for j in rows}
    out = []
    for j in found.values():
        locs = [l[0] for l in j[9] or []]
        if not any(map(in_india, locs)):
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", j[1].lower()).strip("-")
        out.append(dict(id=j[0], title=j[1], url=f"{url}{j[0]}-{slug}", locations=locs, posted=day(j[12][0] if j[12] else None),
                        text="\n".join(x[1] or "" for x in (j[4], j[3], j[10]) if x)))
    return out


def amazon(_):
    def page(offset):
        return get("https://www.amazon.jobs/en/search.json", **{"normalized_country_code[]": "IND"},
                   result_limit=100, offset=offset, sort="recent")

    first = page(0)
    rows = first["jobs"] + [j for p in pmap(page, range(100, min(first["hits"], 9900), 100)) for j in p["jobs"]]
    out = []
    for j in rows:
        posted = re.sub(r"\s+", " ", j.get("posted_date") or "")
        out.append(dict(id=str(j["id_icims"]), title=j["title"], url="https://www.amazon.jobs" + j["job_path"],
                        locations=[j.get("normalized_location") or j.get("location") or "India"], dept=j.get("job_category"),
                        posted=datetime.strptime(posted, "%B %d, %Y").date().isoformat() if posted else None,
                        text=(j.get("basic_qualifications") or "") + "\n" + (j.get("description") or "")))
    return out


def apple(_):
    def hydrate(url, **params):
        m = re.search(r'__staticRouterHydrationData = JSON\.parse\("(.*?)"\);', http("GET", url, params=params).text, re.S)
        if not m:
            raise ValueError("Apple careers page layout changed")
        return json.loads(json.loads(f'"{m.group(1)}"'))["loaderData"]

    def page(n):
        return hydrate("https://jobs.apple.com/en-us/search", location="india-INDC", page=n)["search"]

    first = page(1)
    size = len(first["searchResults"]) or 20
    rows = first["searchResults"] + [
        j for p in pmap(page, range(2, first["totalRecords"] // size + 2)) for j in p["searchResults"]]
    out = []
    for j in rows:
        url = f"https://jobs.apple.com/en-us/details/{j['positionId']}/{j['transformedPostingTitle']}"

        def detail(url=url):
            d = hydrate(url)["jobDetails"]["jobsData"]
            return {"text": "\n".join(str(d.get(k) or "") for k in ("minimumQualifications", "description", "jobSummary"))}

        out.append(dict(id=str(j["positionId"]), title=j["postingTitle"], url=url, posted=day(j.get("postDateInGMT")),
                        dept=(j.get("team") or {}).get("teamName"), detail=detail,
                        locations=[", ".join(filter(None, (l.get("city") or l.get("name"), l.get("countryName"))))
                                   for l in j.get("locations") or []] or ["India"]))
    return out


PLATFORMS = dict(greenhouse=greenhouse, lever=lever, ashby=ashby, workday=workday, eightfold=eightfold, oracle=oracle,
                 smartrecruiters=smartrecruiters, sitemap=sitemap)
CUSTOM = dict(google=google, amazon=amazon, apple=apple, swiggy=swiggy, phonepe=phonepe, deshaw=deshaw, atlassian=atlassian)


def fetch(platform, spec):
    jobs = {j["id"]: j for j in (CUSTOM[spec] if platform == "custom" else PLATFORMS[platform])(spec)}
    return list(jobs.values())
