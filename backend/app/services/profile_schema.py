"""The fields of the master profile. The API, the web page and the form agent all read this list."""
import re

from .skills import canonical, expand, extract

# key, label, kind, section
FIELDS = [
    ("full_name", "Full name", "text", "Contact"), ("email", "Email address", "text", "Contact"), ("phone", "Phone number", "text", "Contact"),
    ("location", "Current location", "text", "Contact"), ("linkedin", "LinkedIn profile", "url", "Contact"), ("github", "GitHub profile", "url", "Contact"),
    ("portfolio", "Portfolio website", "url", "Contact"), ("leetcode", "LeetCode or coding profile", "url", "Contact"),
    ("college", "College and university", "text", "Education"), ("degree", "Degree", "text", "Education"), ("branch", "Branch", "text", "Education"),
    ("year", "Current year", "text", "Education"), ("semester", "Current semester", "text", "Education"), ("cgpa", "CGPA (out of 10)", "text", "Education"),
    ("graduation_year", "Graduation year", "text", "Education"), ("twelfth", "Class XII score", "text", "Education"), ("tenth", "Class X score", "text", "Education"),
    ("summary", "Summary", "longtext", "Skills"), ("languages", "Programming languages", "tags", "Skills"),
    ("frameworks", "Frameworks and technologies", "tags", "Skills"), ("skills", "Technical skills", "tags", "Skills"),
    ("projects", "Projects", "projects", "Experience"), ("experience", "Work experience", "experience", "Experience"),
    ("certifications", "Certifications", "lines", "Experience"), ("achievements", "Achievements", "lines", "Experience"),
    ("activities", "Extracurricular activities", "lines", "Experience"),
]
KINDS = {k: kind for k, _, kind, _ in FIELDS}
LABELS = {k: label for k, label, _, _ in FIELDS}
LIST_KINDS = {"tags", "lines", "projects", "experience"}
TAG_KEYS = ("languages", "frameworks", "skills")
PROJECT_KEYS = ("title", "dates", "link", "tech", "details")
EXPERIENCE_KEYS = ("title", "company", "dates", "details")


def empty() -> dict:
    return {k: ([] if kind in LIST_KINDS else "") for k, kind in KINDS.items()}


def clean(data: dict) -> dict:
    """Keep known fields only, with the right shape."""
    out = {}
    for key, value in data.items():
        kind = KINDS.get(key)
        if not kind:
            continue
        if kind in ("tags", "lines"):
            seen, items = set(), []
            for v in value or []:
                v = str(v).strip()
                if v and v.lower() not in seen:
                    seen.add(v.lower())
                    items.append(v)
            out[key] = items
        elif kind in ("projects", "experience"):
            keys = PROJECT_KEYS if kind == "projects" else EXPERIENCE_KEYS
            out[key] = [{k: str(i.get(k) or "").strip() for k in keys} for i in value or [] if isinstance(i, dict) and any(i.get(k) for k in keys)]
        else:
            out[key] = re.sub(r"[ \t]+", " ", str(value or "")).strip()
    return out


def item_text(item: dict) -> str:
    return " \n".join(item.get(k, "") for k in ("title", "company", "tech", "details"))


def listed_skills(data: dict) -> set[str]:
    return {c for key in TAG_KEYS for s in data.get(key) or [] for c in canonical(s)}


def all_skills(data: dict) -> set[str]:
    """Everything the profile supports: listed skills plus those shown in projects and experience."""
    have = listed_skills(data)
    for key in ("projects", "experience"):
        for item in data.get(key) or []:
            have |= set(extract(item_text(item)))
    for key in ("certifications", "achievements"):
        have |= set(extract("\n".join(data.get(key) or [])))
    return expand(have)


def evidence(data: dict, skill: str) -> list[str]:
    """Titles of projects or jobs that show this skill."""
    out = []
    for key in ("experience", "projects"):
        for item in data.get(key) or []:
            if skill in expand(set(extract(item_text(item)))):
                out.append(short_title(item))
    return out


def short_title(item: dict) -> str:
    t = re.split(r"\s+[–—-]\s+", item.get("title", ""))[0].strip()
    return f"{t} at {item['company']}" if item.get("company") else t
