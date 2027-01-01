"""Cover letters built only from facts in the profile, with a check that flags anything that is not."""
import io
import re
from datetime import date

from pydantic import BaseModel
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from sqlalchemy.orm import Session

from ..models import Job, Letter
from . import llm
from . import skills as sk
from .profile_schema import all_skills, evidence, item_text, short_title

CLICHES = ["i am writing to express", "passionate", "fast-paced", "leverage", "synergy", "delve", "thrilled", "cutting-edge", "esteemed", "perfect fit", "hone my skills", "dynamic environment", "proven track record", "i am confident that"]


class LetterText(BaseModel):
    body: str


def facts(profile: dict) -> str:
    """The profile without contact details, for prompts."""
    lines = [f"Studying: {profile['degree']} {profile['branch']}, {profile['college']}, {profile['year']}, graduating {profile['graduation_year']}"]
    if profile.get("cgpa"):
        lines.append(f"CGPA: {profile['cgpa']}")
    lines.append("Skills: " + ", ".join(profile["languages"] + profile["frameworks"] + profile["skills"]))
    for e in profile["experience"]:
        lines.append(f"Work: {e['title']}, {e['company']} ({e['dates']}): {e['details']}")
    for p in profile["projects"]:
        lines.append(f"Project: {p['title']} ({p['dates']}) using {p['tech']}: {p['details']}")
    for k in ("certifications", "achievements", "activities"):
        lines += [f"{k[:-1].title()}: {x}" for x in profile[k]]
    return "\n".join(lines)


def check(text: str, profile: dict, job: Job | None) -> list[str]:
    """Claims in the text that the profile does not support."""
    out, have = [], all_skills(profile)
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if re.search(r"\b(I|my|I've|I'm)\b", sentence) and not re.search(r"\b(learn|learning|haven't|have not|new to|not yet|eager|want|hope|look forward|don't have|yet to)\b", sentence, re.I):
            out += [f"Mentions {s}, which is not in your profile." for s in sk.extract(sentence) if s not in have]
    known = facts(profile) + (f" {job.title} {job.company} {job.description} {job.stipend}" if job else "") + f" {date.today().year} {date.today().year + 1}"
    numbers = set(re.findall(r"\d+(?:\.\d+)?", known))
    out += [f'The number "{n}" does not appear in your profile or the job description.' for n in re.findall(r"(?<![\w.])\d+(?:\.\d+)?", re.sub(r"https?://\S+", "", text)) if n not in numbers]
    for claim in ("published", "accepted", "won", "award"):
        if re.search(rf"\b{claim}", text, re.I) and not re.search(rf"\b{claim}", known, re.I):
            out.append(f'Says "{claim}", which your profile does not.')
    out += [f'"{c}" reads as generic.' for c in CLICHES if c in text.lower()]
    return list(dict.fromkeys(out))


def _ranked(profile: dict, job: Job) -> list[dict]:
    a = job.analysis or {}
    want = set(a.get("required", []) + a.get("preferred", [])) or set(sk.extract(job.description))
    score = lambda i: len(want & sk.expand(set(sk.extract(item_text(i)))))
    return sorted(profile["projects"], key=score, reverse=True)


def _sentence(detail: str) -> str:
    """'Built a RAG feature...' becomes 'I built a RAG feature...'."""
    first_part, *rest = re.split(r"(?<=\.)\s+(?=[A-Z])", detail.strip())
    tail = "".join(" " + (f"It {x[0].lower() + x[1:]}" if re.match(r"[A-Z][a-z]+s\b", x) else x) for x in rest)
    return _first_person(first_part) + tail


def _first_person(text: str) -> str:
    d = text.strip().rstrip(".")
    first = d.split(" ")[0]
    if first.endswith("ing"):
        return f"My work there is {d[0].lower() + d[1:]}."
    if first.endswith("ed") or first.lower() in {"built", "led", "wrote", "made", "ran", "won"}:
        return f"I {d[0].lower() + d[1:]}."
    return d + "."


def template(profile: dict, job: Job) -> str:
    """Works without AI: assembles the letter from the user's own project descriptions."""
    a, have = job.analysis or {}, all_skills(profile)
    matched = [s for s in a.get("required", []) + a.get("preferred", []) if s in have and evidence(profile, s)][:4]
    study = " ".join(x for x in (profile["year"], profile["degree"], profile["branch"]) if x)
    article = "an" if re.match(r"(?i)[aeio8]|11|18", study) else "a"
    intro = f"I am applying for the {job.title} role at {job.company}. I am {article} {study} student at {profile['college']}" + (f", graduating in {profile['graduation_year']}" if profile["graduation_year"] else "") + "."
    if matched:
        listed = ", ".join(matched[:-1]) + (" and " if len(matched) > 1 else "") + matched[-1]
        intro += f" Your description asks for {listed}, which I have used in the work below."
    paras = [intro]
    for n, p in enumerate(_ranked(profile, job)[:2]):
        points = [x for x in p["details"].split("\n") if x.strip()][: 2 if n == 0 else 1]
        if points:
            paras.append(f"{'The closest example is my project' if n == 0 else 'I also made'} {short_title(p)}. " + " ".join(_sentence(x) for x in points) + (f" The code is at {p['link']}." if p["link"] else ""))
    if profile["experience"]:
        e = profile["experience"][0]
        points = [x for x in e["details"].split("\n") if x.strip()]
        first = points[0] if points else ""
        want = set(a.get("required", []) + a.get("preferred", []))
        fit = lambda x: len(want & sk.expand(set(sk.extract(x))))
        more = max((x for x in points[1:] if _first_person(x).startswith("I ")), key=fit, default="")
        current = "present" in e["dates"].lower()
        paras.append(f"{'I am currently' if current else 'I was'} {'an' if e['title'][:1].lower() in 'aeiou' else 'a'} {e['title']} at {e['company']}. " + (_sentence(first) if first else "") + (" " + _sentence(more) if more and fit(more) else ""))
    paras.append(f"I would be glad to talk through any of this work and how it could help the team at {job.company}.")
    return "\n\n".join([f"Dear {job.company} hiring team,", *paras, f"Regards,\n{profile['full_name']}"])


def write(db: Session, job: Job, profile: dict, tone: str = "") -> Letter:
    """`tone` is an optional instruction from the user, e.g. 'shorter' or 'mention the voice work'."""
    body, by, warnings = "", "template", []
    if llm.available():
        try:
            r = llm.ask(
                "You write short cover letters for a student applying to internships. Rules: use only the facts given about the applicant; never add or inflate a skill, number, result or experience. "
                "If the job asks for something the applicant lacks, leave it out or say plainly they are learning it. 170 to 230 words, 3 or 4 paragraphs. Plain, specific, first person. "
                "Name the one or two projects that fit best and what they do, tied to what this team needs. No stock phrases such as 'I am writing to express', 'passionate', 'leverage', 'thrilled', 'perfect fit'. "
                "No headings, no placeholders. Start with 'Dear <company> hiring team,' and end with 'Regards,' (the name is added later).",
                f"Role: {job.title} at {job.company}\nJob description:\n{llm.untrusted(job.description, 8000)}\n\nFacts about the applicant:\n{facts(profile)}\n"
                + (f"\nThe applicant asked for this change: {tone[:400]}" if tone else ""), LetterText, 1500)
            body, by = re.sub(r"(Regards,).*", r"\1", r.body.strip(), flags=re.S), "ai"
            body = (body if body.endswith("Regards,") else body + "\n\nRegards,") + f"\n{profile['full_name']}"
        except llm.LLMError as e:
            warnings.append(f"AI writing was not available, so this is the standard version. {e}")
    body = body or template(profile, job)
    letter = Letter(job_id=job.id, body=body, written_by=by, warnings=warnings + check(body, profile, job))
    db.add(letter)
    db.commit()
    return letter


def pdf(body: str, profile: dict) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=25 * mm, rightMargin=25 * mm, topMargin=22 * mm, bottomMargin=20 * mm, title="Cover letter", author=profile["full_name"])
    base = ParagraphStyle("b", fontName="Helvetica", fontSize=11, leading=16.5, spaceAfter=10, alignment=TA_LEFT)
    small = ParagraphStyle("s", parent=base, fontSize=10, leading=13, textColor="#444444", spaceAfter=0)
    def esc(s):
        for a, b in (("₹", "Rs. "), ("–", "-"), ("—", "-"), ("“", '"'), ("”", '"'), ("’", "'"), ("‘", "'")):
            s = s.replace(a, b)
        return s.encode("latin-1", "replace").decode("latin-1").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")
    bare = lambda u: re.sub(r"https?://(www\.)?", "", u)
    contact = " | ".join(x for x in (profile["email"], profile["phone"], bare(profile["linkedin"]), bare(profile["github"])) if x)
    flow = [Paragraph(esc(profile["full_name"]), ParagraphStyle("n", parent=base, fontName="Helvetica-Bold", fontSize=15, leading=19, spaceAfter=2)), Paragraph(esc(contact), small), Spacer(1, 9 * mm),
            Paragraph(date.today().strftime("%d %B %Y").lstrip("0"), base)]
    flow += [Paragraph(esc(p), base) for p in body.split("\n\n") if p.strip()]
    doc.build(flow)
    return buf.getvalue()
