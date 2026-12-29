"""Decide whether a posting is (a) in India, (b) a software/AI/data/quant role, (c) early-career."""
import html
import re
from datetime import date

I = re.I
INDIA = re.compile(
    r"\b(india|ind|bengaluru|bangalore|hyderabad|mumbai|pune|gurgaon|gurugram|noida|chennai|delhi|kolkata|"
    r"ahmedabad|gandhinagar|gift city|kochi|trivandrum|thiruvananthapuram|jaipur|coimbatore|indore)\b", I)
NOT_INDIA = re.compile(r"\bpakistan\b", I)


def in_india(location):
    return bool(INDIA.search(location or "")) and not NOT_INDIA.search(location)


# ---------------------------------------------------------------- field (from the title)
OFF_TOPIC = re.compile(
    r"\b(sales|presales|account|accounts|accounting|accountant|recruit\w*|talent|hr|human resources|people|payroll|"
    r"legal|counsel|marketing|finance|financial analyst|tax|audit\w*|procurement|sourcing|supply chain|logistics|"
    r"operations (associate|analyst|specialist|intern)|product manage\w*|product owner|program manage\w*|project manage\w*|"
    r"product analyst|product specialist|designer|ux|ui/ux|graphic|video|content|writer|editor|"
    r"customer|support|help ?desk|success|consultant|consulting|solutions? (engineer|architect|consultant)|technician|"
    r"facilities|mechanical|electrical|civil|manufacturing|process engineer|industrial|chemical|"
    r"hardware|silicon|asic|rtl|soc|vlsi|dft|dfx|fpga|physical design|verification|layout|analog|mixed.signal|"
    r"rf|circuit|package|packaging|board design|emulation|standard cell|cad engineer|yield|"
    r"hw|gtm|go.to.market|representative|portfolio|threat intelligence|information (mgt|management)|"
    r"(reference )?data(/information)? (management|mgt|entry|operations|cent(er|re)|privacy|governance|steward\w*|collection|services)|"
    r"business (analyst|development|intelligence analyst)|risk|compliance|fraud|"
    r"teacher|nurse|driver partner|annotat\w*|trainer|community|office|administrator|admin)\b", I)
FIELDS = [
    ("SWE", re.compile(r"\b(threat|security|vulnerability|malware) (research\w*|engineer|developer)\b", I)),
    ("Quant", re.compile(r"\b(quant\w*|trader|trading|algo(rithmic)? (trad\w*|research\w*)|alpha research\w*)\b", I)),
    ("AI/ML", re.compile(
        r"\b(machine learning|ml|mle|ai|a\.i|artificial intelligence|deep learning|nlp|llms?|gen ?ai|computer vision|"
        r"applied scien\w*|research (scientist|engineer|fellow|associate|(ph\.? ?d\.? )?intern)|researcher|"
        r"pre.?doc\w*|robotics|speech|perception)\b", I)),
    ("Data", re.compile(r"\b(data|analytics engineer|business intel\w* engineer|etl|big ?data|database|bi (engineer|developer))\b", I)),
    ("Systems", re.compile(
        r"(c\+\+|\b(systems? (software|engineer\w*|programm\w*|develop\w*|intern)|kernel|firmware|embedded|compiler|"
        r"device drivers?|low.latency|infrastructure|sre|reliability engineer\w*|site reliability|devops|platform engineer\w*|distributed|storage|"
        r"gpu|cloud (engineer|developer)|linux|production engineer\w*|network(ing)? (software|engineer|developer))\b)", I)),
    ("SWE", re.compile(
        r"\b(software|sw|sde|swe|sdet|develop(er|ment)|programmer|back.?end|front.?end|full.?stack|android|ios|mobile|web|java|"
        r"python|golang|member of technical staff|mts|member,? tech|technology (analyst|associate|intern)|application\w* engineer|"
        r"security engineer|automation engineer|qa engineer|quality assurance engineer|test engineer|computer scientist|tech(nology)? (graduate|intern))\b", I)),
]
# Titles such as "Intern" or "Graduate Engineer Trainee" say nothing about the field: look at the department and text.
GENERIC = re.compile(
    r"^\W*((associate|apprentice(ship)?|technology|hire|hiring|summer|winter|graduate|university|campus|student|engineering|engineer|technical|tech|new grad|trainee|early careers?|"
    r"program(me)?|india|intern(ship)?|20\d\d|i|1)\W*)+$", I)
SOFTWARE_TEXT = re.compile(r"\b(software (engineer|develop)\w*|data structures|computer science|programming languages?|python|c\+\+)\b", I)


def _match(text):
    return next((name for name, rx in FIELDS if rx.search(text)), None)


def tidy(title):
    return title.replace("_", " ").strip()


def field_of(title, dept="", text=""):
    title = tidy(title)
    # Judge by the role itself when it is clear: in "Applied Scientist I, Prime Video" or "SDE I Intern,
    # Amazon University Talent Acquisition" the words after the comma only name the team.
    role = re.split(r"[,|(]| [-–—:] ", title)[0]
    if _match(role) and not OFF_TOPIC.search(role):
        return _match(role)
    if OFF_TOPIC.search(title):
        return None
    if _match(title):
        return _match(title)
    if GENERIC.match(title) and not OFF_TOPIC.search(dept or ""):
        return _match(dept or "") or ("SWE" if len(SOFTWARE_TEXT.findall(text or "")) >= 2 else None)
    return None


def maybe_relevant(title):
    """Cheap title-only check, used before spending a request on the full description."""
    return not too_senior(title) and bool(field_of(title) or GENERIC.match(tidy(title)))


# ---------------------------------------------------------------- level
SENIOR = re.compile(
    r"\b(senior|sr|snr|staff|principal|lead|leader|manager|mgr|director|head|architect|vp|avp|svp|vice president|president|"
    r"chief|distinguished|fellow|expert|specialist|experienced|partner|smts|lmts|pmts|ii|iii|iv|v|vi|l[4-9]|"
    r"(sde|swe|mts|engineer|developer|scientist|analyst|level|grade)\W{0,3}[2-9])\b|\b[2-9]\s*$", I)
STAFF_OK = re.compile(r"member of (the )?technical staff|research fellow", I)
_Y = date.today().year
GRAD_YEARS = f"({_Y}|{_Y + 1}|{_Y + 2})"
INTERN = re.compile(r"\b(intern|interns|internship|student researcher|apprentice\w*|summer analyst|co.op|working student)\b", I)
NEW_GRAD = re.compile(
    r"\b(new.?grad\w*|(recent |fresh )?graduates?|university|campus|early.careers?|freshers?|entry.level|junior|jr|trainee|"
    r"pre.?doc\w*|" + GRAD_YEARS + r")\b", I)
CAMPUS = re.compile(r"\b(campus hir\w+|new.?grad\w*|university grad\w*)\b", I)
LEVEL_ONE = re.compile(
    r"\bassociate (software|data|ml|ai|machine|sde|engineer|developer|scientist|quant\w*|member|site|devops|systems?|applied)|"
    r"\b(sde|swe|mts|engineer|developer|scientist|analyst|staff|sdet)\W{0,3}(i|1)\b", I)
GRAD_TEXT = re.compile(
    r"\b(new grad(uate)?s?|recent(ly)? graduat\w+|fresh graduates?|freshers?|final.year student|"
    r"graduat\w+ (in|by|between|class of) [^.\n]{0,25}" + GRAD_YEARS + r"|(class|batch) of " + GRAD_YEARS +
    r"|" + GRAD_YEARS + r" (batch|graduates?|pass.?outs?)|entry.level|no (prior|previous) (work )?experience)\b", I)
PHD = re.compile(r"\bph\.?\s?d\b|\bdoctoral\b(?<!pre-doctoral)(?<!predoctoral)", I)


def too_senior(title):
    title = STAFF_OK.sub(" ", tidy(title))
    title = re.sub(r"\bi\s*/\s*ii\b", "I", title, flags=I)  # "Engineer I/II" is open to level 1
    title = re.sub(r"\b(\w+)\s*/\s*(senior|sr\.?) \1\b", r"\1", title, flags=I)  # so is "Member/Senior Member"
    if CAMPUS.search(title):  # "2027 Campus Hire, Sr. Engineer" is the campus grade for master's graduates
        title = re.sub(r"\b(sr|senior)\b", "", title, flags=I)
    return bool(SENIOR.search(YEARS.sub(" ", title)))


WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}
_NUM = r"(\d{1,2}(?:\.\d)?|" + "|".join(WORDS) + r")"
YEARS = re.compile(
    _NUM + r"\s*(?:\(\d+\)\s*)?(?:\+|plus|or more)?\s*(?:(?:-|–|—|to)\s*" + _NUM + r"\s*\+?\s*)?(?:\+\s*)?(?:years?|yrs?)\b", I)
EXPERIENCE = re.compile(r"\b(experience|exp|minimum|at least|hands.on|track record|expertise|proficien\w+|background)\b", I)
# "2-4 years in analytics engineering" counts; "in less than three years", "the next 2-3 years" do not.
DOING = re.compile(r"\s*\W{0,2}\s*(of|in|as|with|\w+ing)\b", I)
NOT_YOU = re.compile(r"\b(for|over|past|last|next|than|within|every|the|previous|first)\s*$", I)
PREFERRED = re.compile(
    r"(?:^|\n)[^\n.]{0,40}\b(preferred|desired|desirable|bonus|nice.to.haves?|good.to.haves?|recommended|pluses)\b[^\n.]{0,40}(?:\n|:|$)|"
    r"\b(preferred|desired|recommended) (qualifications|skills|experience)\b", I)
REQUIRED = re.compile(
    r"\b(minimum|basic|required|mandatory|key) (qualifications?|requirements?|skills|experience|education)\b|"
    r"(?:^|\n)\W*(requirements?|qualifications?|must.haves?|what (you|we)\W[^\n]{0,40}|your skills[^\n]{0,30}|who you are|you have)\W*(?:\n|$)", I)
OR = re.compile(r"\bOR\b|[\n;(]\W*or\b")
DOCTORATE = re.compile(r"\bph\.?\s?d|\bdoctora", I)
OTHER_DEGREE = re.compile(r"\b(bachelor|master|b\.?\s?tech|m\.?\s?tech|b\.?e\b|m\.?s\b|b\.?s\b)", I)


def plain(text):
    """HTML (possibly double-escaped) to text, keeping line breaks so headings stay on their own line."""
    text = html.unescape(html.unescape(text or ""))
    text = re.sub(r"<(br|/p|/li|/h\d|/div|/ul|/tr)[^>]*>", "\n", text, flags=I)
    text = re.sub(r"<[^>]+>", " ", text).replace("\xa0", " ")
    return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t]+", " ", text)).strip()


def _last(rx, text, end):
    return max((m.start() for m in rx.finditer(text, 0, end)), default=-1)


def min_years(text):
    """Years of experience required, or None when the posting does not say.

    Several requirements all apply, so the largest wins; alternatives joined by OR ("Bachelor's + 2 years
    OR Master's + 1 year") count as their smallest, leaving out a PhD-only alternative. Numbers under a
    "preferred" heading matter only when no other number is given.
    """
    groups, preferred, prev_end = [], [], None
    for m in YEARS.finditer(text):
        around = text[max(0, m.start() - 70):m.end() + 90]
        value = float(WORDS.get(m.group(1).lower(), m.group(1)))
        if value > 20 or not (EXPERIENCE.search(around) or
                              DOING.match(text, m.end()) and not NOT_YOU.search(text[:m.start()][-20:])):
            continue
        if _last(PREFERRED, text, m.start()) > _last(REQUIRED, text, m.start()):
            preferred.append(value)
            continue
        between = text[prev_end:m.start()] if prev_end is not None else ""
        joins = list(OR.finditer(between)) if len(between) < 400 else []
        if joins:
            option = between[joins[-1].start():]
            if not (DOCTORATE.search(option) and not OTHER_DEGREE.search(option)):
                groups[-1] = min(groups[-1], value)
        else:
            groups.append(value)
        prev_end = m.end()
    if groups:
        return max(groups)
    return min(preferred) if preferred else None


def facts(text):
    """The few things kept from a description, so it never has to be downloaded twice."""
    text = plain(text)
    return {"years": min_years(text), "grad": bool(GRAD_TEXT.search(text)), "software": len(SOFTWARE_TEXT.findall(text)) >= 2}


def level_of(title, f):
    """'intern', 'newgrad', 'unstated' (no experience requirement given) or None (not early-career)."""
    title = tidy(title)
    if too_senior(title):
        return None
    stated = YEARS.search(title)  # "Software Engineer - Go - 5 to 8 yrs"
    if stated:
        return "newgrad" if float(WORDS.get(stated.group(1).lower(), stated.group(1))) <= 1 else None
    if INTERN.search(title):
        return "intern"
    years = f.get("years")
    if NEW_GRAD.search(title):
        return "newgrad" if years is None or years <= 2 else None
    if years is not None:
        return "newgrad" if years <= 1 else None
    if LEVEL_ONE.search(title) or f.get("grad"):
        return "newgrad"
    return "unstated"


def is_phd(title):
    return bool(PHD.search(title))
