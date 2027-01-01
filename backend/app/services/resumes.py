"""Resume versions: storing them encrypted, reading them, and choosing one per internship."""
import logging
import secrets

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_config
from ..crypto import decrypt, encrypt
from ..models import Job, Resume
from . import llm, matching, resume_parser as rp
from .profile_schema import all_skills, clean
from .resume_parser import diff

log = logging.getLogger(__name__)
MIMES = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


class AIProject(BaseModel):
    title: str
    dates: str
    link: str
    tech: str
    details: str


class AIExperience(BaseModel):
    title: str
    company: str
    dates: str
    details: str


class AIResume(BaseModel):
    college: str
    degree: str
    branch: str
    cgpa: str
    graduation_year: str
    summary: str
    languages: list[str]
    frameworks: list[str]
    skills: list[str]
    projects: list[AIProject]
    experience: list[AIExperience]
    certifications: list[str]
    achievements: list[str]
    activities: list[str]


def read_with_ai(text: str, rules: dict) -> dict:
    """AI reading with the contact details removed first. Values not present in the resume are dropped."""
    hidden = text
    for k in ("full_name", "email", "phone"):
        if rules.get(k):
            hidden = hidden.replace(rules[k], f"[{k}]")
    hidden = hidden.replace(rules.get("phone", "").replace(" ", "") or "\0", "[phone]")
    r = llm.ask("Extract structured data from this resume. Copy wording exactly; do not improve, infer or add anything. Use an empty string or list when something is absent. "
                "Put one bullet per line in details.", llm.untrusted(hidden, 20000), AIResume, 6000).model_dump()
    squash = lambda s: "".join(ch for ch in s.lower() if ch.isalnum())
    source = squash(text)
    out = dict(rules)
    for k, v in clean(r).items():
        if isinstance(v, str):
            if v and squash(v) in source:
                out[k] = v
        elif v and isinstance(v[0], str):
            out[k] = [x for x in v if squash(x) in source] or rules[k]
        elif v:
            kept = [i for i in v if squash(i["title"]) in source]
            for i in kept:
                i["details"] = "\n".join(x for x in i["details"].split("\n") if squash(x) in source)
                old = next((o for o in rules[k] if squash(o["title"])[:12] == squash(i["title"])[:12]), {})
                i["link"] = old.get("link") or i.get("link", "") if k == "projects" else ""
            out[k] = clean({k: kept})[k] or rules[k]
    return clean(out)


def add(db: Session, data: bytes, filename: str, label: str = "") -> Resume:
    text, links, big = rp.read_file(data, filename)
    parsed, by = rp.parse_rules(text, links, big), "rules"
    warnings = rp.health_check(text, parsed)
    if llm.available():
        try:
            parsed, by = read_with_ai(text, parsed), "ai"
        except llm.LLMError as e:
            warnings.append(f"AI reading was skipped: {e}")
    folder = get_config().data_dir / "resumes"
    folder.mkdir(exist_ok=True)
    stored = secrets.token_hex(12) + ".enc"
    (folder / stored).write_bytes(encrypt(data))
    ext = filename[filename.rfind("."):].lower()
    first = db.scalar(select(Resume.id).where(~Resume.archived)) is None
    r = Resume(label=(label.strip() or filename.rsplit(".", 1)[0])[:200], filename=filename[-255:], mime=MIMES[ext], stored_as=stored, text=text, parsed=parsed,
               warnings=warnings, parsed_by=by, is_default=first, roles=[])
    db.add(r)
    db.commit()
    return r


def file_bytes(r: Resume) -> bytes:
    return decrypt((get_config().data_dir / "resumes" / r.stored_as).read_bytes())


def choose(db: Session, job: Job) -> Resume | None:
    """Best version for a job: never an unfinished one if there is a choice, then one tagged for this kind of role, then the best skill overlap, then the default."""
    options = list(db.scalars(select(Resume).where(~Resume.archived)))
    if not options:
        return None
    fam, wanted = matching.family(job.title), set(job.analysis.get("required", []) + job.analysis.get("preferred", []))
    return max(options, key=lambda r: (not any("placeholder" in w for w in r.warnings), bool(fam & set(r.roles)), len(wanted & all_skills(r.parsed)), r.is_default, r.created_at))


__all__ = ["add", "choose", "diff", "file_bytes", "read_with_ai"]
