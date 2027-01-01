"""Reads a job description and scores it against the master profile.

The score is always computed by these rules, never by an AI model, so the same profile and job
give the same number and every point can be explained. AI may only improve the reading of the
job description (which skills are required, stipend, deadline).
"""
import hashlib
import html
import re
from datetime import date, timedelta

from bs4 import BeautifulSoup
from pydantic import BaseModel

from . import llm
from . import skills as sk
from .profile_schema import all_skills, evidence

WEIGHTS = {"required": 50, "preferred": 10, "role": 15, "eligibility": 15, "evidence": 10}

FAMILIES = {
    "ai": r"\b(ai|a\.i\.|artificial intelligence|gen ?ai|generative|llm|agentic|agents?|nlp|speech|computer vision|research engineer\w*)\b",
    "ml": r"\b(ml|machine learning|deep learning|ai/ml|mlops)\b",
    "data": r"\b(data scien\w+|data analy\w+|data engineer\w*|analytics|de intern)\b",
    "backend": r"\b(back ?-?end|python develop\w+|api)\b",
    "frontend": r"\b(front ?-?end|react|ui develop\w+|web develop\w+)\b",
    "fullstack": r"\bfull ?-?stack\b",
    "software": r"\b(software|sde|swe|developer|programmer|engineering intern|product engineer\w*|automation engineer)\b",
}
NEAR = {"ai": {"ml": 1, "data": .7, "software": .6, "backend": .6}, "ml": {"ai": 1, "data": .8, "software": .6}, "data": {"ml": .8, "ai": .7, "software": .5},
        "backend": {"software": .9, "fullstack": .8, "ai": .5}, "frontend": {"fullstack": .8, "software": .8}, "fullstack": {"software": .9, "backend": .8, "frontend": .8},
        "software": {"backend": .9, "fullstack": .9, "frontend": .7, "ai": .6, "ml": .5}}
CITIES = r"bengaluru|bangalore|hyderabad|pune|mumbai|delhi|gurgaon|gurugram|noida|chennai|kolkata|bhubaneswar|ahmedabad|jaipur|kochi|indore|chandigarh|coimbatore|trivandrum|thiruvananthapuram"


def plain(text: str) -> str:
    """HTML (possibly escaped) to readable text with line breaks kept."""
    if not text:
        return ""
    if "&lt;" in text:
        text = html.unescape(text)
    if re.search(r"<\w+[^>]*>", text):
        soup = BeautifulSoup(text, "html.parser")
        for t in soup(["script", "style"]):
            t.decompose()
        for t in soup.find_all(["br", "p", "li", "div", "h1", "h2", "h3", "h4", "h5", "tr", "ul"]):
            t.insert_before("\n")
            if t.name == "li":
                t.insert(0, "• ")
        text = soup.get_text()
    text = html.unescape(text).replace("\xa0", " ").replace("\u200b", "")
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", "\n".join(re.sub(r"[ \t]+", " ", x).strip() for x in text.split("\n"))).strip()


def fingerprint(title: str, company: str, location: str = "") -> str:
    """The same internship found twice (or on two sites) gets the same fingerprint."""
    t = re.sub(r"\(.*?\)|\b(20\d\d|summer|winter|spring|fall|remote|hybrid|onsite|hiring|the|an?|for)\b", " ", title.lower())
    t = " ".join(sorted(set(re.sub(r"internship|trainee", "intern", re.sub(r"[^a-z0-9+ ]", " ", t)).split())))
    c = re.sub(r"\b(pvt|private|ltd|limited|inc|llc|llp|technologies|technology|labs?|india|careers)\b|[^a-z0-9]", "", company.lower().replace(".", ""))
    city = re.search(CITIES, location.lower())
    city = {"bangalore": "bengaluru", "gurgaon": "gurugram"}.get(city.group(), city.group()) if city else ""
    return hashlib.sha256(f"{t}|{c}|{city}".encode()).hexdigest()[:40]


def family(title: str) -> set[str]:
    return {f for f, pat in FAMILIES.items() if re.search(pat, title, re.I)}


def is_internship(title: str, kind: str = "") -> bool:
    return bool(re.search(r"\b(intern|interns|internship|trainee|apprentice\w*|co-?op|working student)\b", f"{title} {kind}", re.I))


# ---------------------------------------------------------------- reading the description

PREF = r"(nice[- ]to[- ]have|good[- ]to[- ]have|preferred( (qualifications|skills))?|bonus( points)?|plus points|it'?s a plus|brownie points|would be (a plus|great)|even better|differentiators?|extra credit|optional)"
REQ = r"(requirements?|qualifications?|must[- ]have|what (we'?re|we are) looking for|who you are|you (should )?have|skills? required|required skills?|minimum|eligibility|what you('ll)? (need|bring)|about you|tech stack|skills)"
OTHER = r"(responsibilit\w+|what you('ll| will) do|about (the )?(us|company|team|role)|benefits|perks|what we offer|why join|role overview|compensation|how to apply|equal opportunity)"


def _split(text: str) -> dict[str, str]:
    out, cur = {"required": "", "preferred": "", "body": ""}, "body"
    for line in text.split("\n"):
        head = line.strip(" *#:•-")
        if 0 < len(head) < 70 and not line.startswith("•"):
            if re.search(PREF, head, re.I):
                cur = "preferred"
            elif re.search(OTHER, head, re.I):
                cur = "body"
            elif re.search(REQ, head, re.I):
                cur = "required"
        inline = cur != "preferred" and re.search(PREF, line, re.I) and len(head) >= 20
        out["preferred" if inline else cur] += line + "\n"
    return out


def _date(s: str, today: date) -> date | None:
    months = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
    if m := re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s*(20\d\d)?", s):
        d, mon, y = m.group(1), m.group(2), m.group(3)
    elif m := re.search(r"([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s*(20\d\d)?", s):
        mon, d, y = m.groups()
    elif m := re.search(r"(20\d\d)-(\d\d)-(\d\d)", s):
        return _safe(int(m[1]), int(m[2]), int(m[3]))
    elif m := re.search(r"(\d{1,2})[/.](\d{1,2})[/.](20\d\d)", s):  # day first, as written in India
        return _safe(int(m[3]), int(m[2]), int(m[1]))
    else:
        return None
    month = months.get(mon[:3].lower())
    if not month:
        return None
    if y:
        return _safe(int(y), month, int(d))
    guess = _safe(today.year, month, int(d))
    return _safe(today.year + 1, month, int(d)) if guess and guess < today - timedelta(days=60) else guess


def _safe(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def read_description(title: str, text: str, location: str = "", today: date | None = None) -> dict:
    today = today or date.today()
    parts = _split(text)
    preferred = sk.extract(parts["preferred"])
    required = [s for s in sk.extract(parts["required"]) if s not in preferred] if parts["required"].strip() else []
    any_of = []  # "PyTorch or TensorFlow" is one requirement, met by either
    for line in re.split(r"\n|(?<=[a-z)])\.\s", parts["required"] + parts["body"]):
        for m in re.finditer(r"[^,;]+(?:,[^,;]+)*,?\s+or\s+[^,;]+", line):
            options = [s for s in sk.extract(m.group()) if s not in sk.extract(line[:m.start()])]
            left, right = m.group().rsplit(" or ", 1)
            tail, head = sk.extract(" ".join(left.split()[-5:])), sk.extract(" ".join(right.split()[:4]))
            group = [s for s in options if s in tail or s in head]
            if len(group) > 1 and head:
                any_of.append(group)
    guessed = False
    if len(required) < 2:  # no clear requirements section: use the whole description
        required, guessed = [s for s in sk.extract(title + "\n" + parts["required"] + parts["body"]) if s not in preferred], True
    low = f"{title}\n{location}\n{text}"
    mode = ("Hybrid" if re.search(r"\bhybrid\b", low, re.I) else "Remote" if re.search(r"\b(remote|work from home|wfh|virtual)\b", f"{title} {location} {text[:1500]}", re.I)
            and not re.search(r"(not|no) (a )?remote", low, re.I) else "On-site" if re.search(r"\b(on-?site|in[- ]office|work from office|wfo)\b", low, re.I) else "")
    stipend = ""
    money = r"(?:₹|rs\.?|inr)\s?\d[\d,.]*\s?k?(?:\s?(?:-|–|to)\s?(?:₹|rs\.?|inr)?\s?\d[\d,.]*\s?k?)?(?:\s?(?:/|per|a)\s?(?:month|mo|week|hour|annum|year))?|\d[\d,.]*\s?k?(?:\s?(?:-|–|to)\s?\d[\d,.]*\s?k?)?\s?(?:inr|lpa)(?:\s?(?:/|per)\s?month)?|\$\s?\d[\d,.]*k?(?:\s?(?:-|–|to)\s?\$?\s?\d[\d,.]*k?)?\s?(?:/|per|an?)\s?(?:month|hour|hr|week|year)"
    for m in re.finditer(money, text, re.I):
        around = text[max(0, m.start() - 70): m.end() + 40]
        if re.search(r"stipend|salary|compensation|pay|ctc|month|hour|₹", around, re.I) and not re.search(r"million|crore|funding|raised|revenue|valuation", around, re.I):
            stipend = m.group().strip(" .,")
            break
    paid = False if re.search(r"\b(unpaid|no stipend|non-paid|voluntary position)\b", text, re.I) else True if stipend or re.search(r"\bpaid (internship|position)|stipend\b", text, re.I) else None
    dur = re.search(r"(\d{1,2})\s?(?:-|–|to)?\s?(\d{1,2})?\s?[- ]?(months?|weeks?)\b(?! (?:of|prior|notice)\b)", text, re.I)
    months = None
    if dur:
        n = int(dur.group(2) or dur.group(1))
        months = n if dur.group(3).lower().startswith("m") else max(1, round(n / 4.3))
        if months > 24:
            dur = months = None
    dl = re.search(r"(?:deadline|apply (?:by|before)|last date|applications? close[sd]?(?: on)?|closes on|closing date)[^\n\d]{0,30}([^\n]{4,40})", text, re.I)
    deadline = _date(text[dl.start():dl.end()], today) if dl else None
    return {"required": required, "preferred": preferred, "any_of": any_of, "guessed": guessed, "work_mode": mode, "stipend": stipend, "paid": paid,
            "duration": dur.group().strip() if dur else "", "duration_months": months, "deadline": deadline.isoformat() if deadline else None,
            "rules": _eligibility_rules(title, text), "read_by": "rules"}


def _eligibility_rules(title: str, text: str) -> dict:
    out: dict = {}
    if m := re.search(r"(\d{1,2})\s?(?:\+|-\s?\d{1,2}|–\s?\d{1,2}|to \d{1,2})?\s?\+?\s?(?:years?|yrs?)(?: of)?(?:[^.\n]{0,40}?(?:experience|exp\b)| in (?:deep|machine|software|data|applied|ai))", text, re.I):
        out["min_years"] = int(m.group(1))
    years = set()
    for m in re.finditer(r"(?:batch|graduat\w+|class of|passing out|pass(?:ed)?[- ]?out)[^.\n]{0,45}|[^.\n]{0,25}\b(?:batch|graduates?|passouts?)\b", text, re.I):
        found = [int(y) for y in re.findall(r"\b(20[23]\d)\b", m.group())]
        if len(found) == 2 and re.search(r"20\d\d\s?(?:-|–|to|and)\s?20\d\d|between", m.group()) and 0 < found[1] - found[0] < 5:
            found = list(range(found[0], found[1] + 1))
        years |= set(found)
    if years:
        out["graduation_years"] = sorted(years)
    if re.search(r"\b(ph\.?d|doctoral)\b", title, re.I) or re.search(r"(currently )?(pursuing|enrolled in)( a| an| your)? ?(ph\.?d|doctoral)(?![^.\n]{0,30}(or|/))", text, re.I):
        out["degree_level"] = "PhD"
    elif re.search(r"\b(mba|master'?s)\b", title, re.I):
        out["degree_level"] = "Master's"
    elif (re.search(r"[^\n]*\b(M\.?\s?Tech|M\.?S\.?|Master'?s?|Ph\.?\s?D)\b[^\n]*", text) and re.search(r"(?im)^.{0,40}\b(M\.?\s?Tech|M\.S\.?|Master'?s|Ph\.?\s?D\.?)\b.{0,80}\b(in|degree|student|or|from)\b", text)
          and not re.search(r"\b(B\.?\s?Tech|B\.?E\b|B\.?S\.?c?\b|Bachelor|undergrad\w*|BCA|any degree|engineering student)", text, re.I)):
        out["degree_level"] = "Master's"
    if m := re.search(r"(?:minimum|min\.?|at least)\s*(?:a )?(?:cgpa|gpa)[^\d\n]{0,10}(\d(?:\.\d+)?)|(?:cgpa|gpa)[^\d\n]{0,18}(\d(?:\.\d+)?)\s?(?:\+|and above|or above|or higher)", text, re.I):
        out["min_cgpa"] = float(m.group(1) or m.group(2))
    return out


class JDReading(BaseModel):
    required_skills: list[str]
    preferred_skills: list[str]
    stipend: str
    duration: str
    deadline_iso: str


def read_with_ai(title: str, text: str, base: dict) -> dict:
    """Let the model separate required from preferred skills. Every skill must really occur in the text."""
    r = llm.ask("You read internship descriptions. List the technical skills the description states as required and, separately, as preferred. "
                "Use short names, e.g. 'PyTorch', 'REST APIs'. Do not add skills that are not stated. Use an empty string for stipend, duration or deadline when not stated.",
                f"Title: {title}\n{llm.untrusted(text)}", JDReading, 1500)
    stated = set(sk.extract(title + "\n" + text))
    pick = lambda xs: [c for x in xs for c in sk.canonical(x) if c in stated or c.lower() in text.lower()]
    req = list(dict.fromkeys(pick(r.required_skills)))
    pref = [s for s in dict.fromkeys(pick(r.preferred_skills)) if s not in req]
    out = {**base, "read_by": "ai"}
    if req:
        out |= {"required": req, "preferred": pref, "guessed": False}
    if not out["stipend"] and r.stipend and r.stipend.lower() in text.lower():
        out |= {"stipend": r.stipend[:120], "paid": True}
    if not out["duration"] and r.duration and r.duration.lower() in text.lower():
        out["duration"] = r.duration[:80]
    if not out["deadline"] and re.fullmatch(r"20\d\d-\d\d-\d\d", r.deadline_iso or ""):
        out["deadline"] = r.deadline_iso
    return out


# ---------------------------------------------------------------- scoring

def score(job_title: str, analysis: dict, profile: dict, target_roles: list[str], deadline: date | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    have = all_skills(profile)

    def check(skills):
        rows = []
        for s in skills:
            if s in have:
                rows.append({"skill": s, "state": "have", "proof": evidence(profile, s)[:3]})
            elif near := sk.related_to(s, have):
                rows.append({"skill": s, "state": "related", "proof": [near]})
            else:
                rows.append({"skill": s, "state": "missing", "proof": []})
        return rows

    credit = lambda rows: sum({"have": 1, "related": .5, "missing": 0}[r["state"]] for r in rows) / len(rows)
    req, pref = check(analysis.get("required", [])), check(analysis.get("preferred", []))
    met = {s for g in analysis.get("any_of", []) if set(g) & have for s in g if s not in have}
    req = [r for r in req if r["skill"] not in met]  # covered by an alternative the profile has
    parts: dict[str, tuple[float, str]] = {}
    if req:
        n = sum(r["state"] == "have" for r in req)
        parts["required"] = (credit(req), f"{n} of {len(req)} required skills")
    if pref:
        n = sum(r["state"] == "have" for r in pref)
        parts["preferred"] = (credit(pref), f"{n} of {len(pref)} preferred skills")

    job_fam, mine = family(job_title), set().union(*(family(r) for r in target_roles)) if target_roles else set()
    fit = max([1.0 if f in mine else max([NEAR.get(m, {}).get(f, 0) for m in mine], default=0) for f in job_fam], default=0.3)
    parts["role"] = (fit, "One of your target roles" if fit == 1 else "Close to your target roles" if fit >= .5 else "Outside your target roles")

    blockers, rules = [], analysis.get("rules", {})
    grad = str(profile.get("graduation_year") or "")
    if rules.get("graduation_years") and grad.isdigit() and int(grad) not in rules["graduation_years"]:
        blockers.append(f"Asks for {', '.join(map(str, rules['graduation_years']))} graduates; you graduate in {grad}")
    if rules.get("min_years", 0) >= 2:
        blockers.append(f"Asks for {rules['min_years']}+ years of experience")
    degree = profile.get("degree", "")
    if rules.get("degree_level") == "PhD" and not re.search(r"ph\.?d", degree, re.I):
        blockers.append("For PhD students")
    if rules.get("degree_level") == "Master's" and not re.search(r"^m|master", degree, re.I):
        blockers.append("For master's students")
    try:
        if rules.get("min_cgpa") and profile.get("cgpa") and float(profile["cgpa"]) < rules["min_cgpa"] <= 10:
            blockers.append(f"Needs a CGPA of {rules['min_cgpa']}; yours is {profile['cgpa']}")
    except ValueError:
        pass
    if deadline and deadline < today:
        blockers.append("The deadline has passed")
    parts["eligibility"] = (0 if blockers else 1, blockers[0] if blockers else "No eligibility problem found")

    wanted = [r for r in req + pref if r["state"] == "have"]
    proven = [r for r in wanted if r["proof"]]
    if wanted:
        parts["evidence"] = (len(proven) / len(wanted), f"{len(proven)} of {len(wanted)} matching skills shown in your projects or work")

    total = sum(WEIGHTS[k] for k in parts)
    value = round(100 * sum(WEIGHTS[k] * v for k, (v, _) in parts.items()) / total)
    thin = len(req) < 3
    if blockers:
        value = min(value, 40)
    elif not req:
        value = min(value, 45)
    elif thin:
        value = min(value, 75)
    recommendation = ("Not eligible" if blockers else "Needs a look" if not req else "Apply" if value >= 70 else "Worth a try" if value >= 50 else "Skip for now")
    tally: dict[str, int] = {}
    for r in wanted:
        for p in r["proof"]:
            tally[p] = tally.get(p, 0) + 1
    return {"score": value, "recommendation": recommendation, "required": req, "preferred": pref, "blockers": blockers,
            "missing": [r["skill"] for r in req if r["state"] == "missing"], "projects": sorted(tally, key=tally.get, reverse=True)[:4], "thin": thin,
            "parts": [{"key": k, "points": round(100 * WEIGHTS[k] * v / total), "max": round(100 * WEIGHTS[k] / total), "why": why} for k, (v, why) in parts.items()]}
