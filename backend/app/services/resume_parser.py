"""Turns a PDF or DOCX resume into structured profile data.

Rules run always. When an AI key is configured the AI reading is used instead, with the rules
filling anything it left out. Either way the user confirms each field before it is trusted.
"""
import io
import re
from datetime import date

import docx
import pdfplumber

from . import skills as sk
from .profile_schema import clean, empty

MAX_BYTES = 8 * 1024 * 1024
HEADINGS = {
    "summary": r"(professional |career )?(summary|objective|profile)|about me",
    "education": r"educations?|academic (background|details|qualifications?)",
    "experience": r"(work |professional |research |internship )?experiences?|internships?|employment( history)?",
    "projects": r"(personal |academic |key |selected )?projects?",
    "skills": r"(technical |core )?skills?( (&|and) (tools|interests))?|technologies|technical proficienc(y|ies)",
    "certifications": r"certifications?|certificates?|courses?( (&|and) certifications?)?|licenses? (&|and) certifications?",
    "achievements": r"achievements?|awards?( (&|and) (honou?rs|achievements?))?|honou?rs",
    "certs_and_achievements": r"certifications? (&|and) achievements?|achievements? (&|and) certifications?",
    "activities": r"(extra[- ]?curricular )?activities|positions? of responsibility|leadership|volunteer(ing)?( experience)?|extra[- ]?curriculars?",
}
MONTH = r"(?:\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|mmm))[a-z]*\.?"
DATE = rf"(?:{MONTH}\s*,?\s*)?(?:19|20)\d\d"
RANGE = re.compile(rf"({DATE})\s*(?:-|–|—|to)\s*({DATE}|present|current|ongoing|now)?\s*$", re.I)
BULLET = re.compile(r"^\s*[•●▪◦‣∙·*\-–»➢]\s+")


class ResumeError(ValueError):
    pass


def read_file(data: bytes, filename: str) -> tuple[str, list[str], str]:
    """Returns (text, links, biggest line on page one)."""
    if len(data) > MAX_BYTES:
        raise ResumeError("This file is larger than 8 MB. Export a smaller PDF and try again.")
    name = filename.lower()
    if name.endswith(".pdf") and data[:1024].find(b"%PDF") >= 0:
        return _read_pdf(data)
    if name.endswith(".docx") and data[:2] == b"PK":
        return _read_docx(data)
    raise ResumeError("Upload a PDF or DOCX file.")


def _read_pdf(data: bytes):
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) > 15:
                raise ResumeError("This PDF has more than 15 pages, so it is probably not a resume.")
            text = "\n".join(p.extract_text() or "" for p in pdf.pages)
            links = [h["uri"] for p in pdf.pages for h in p.hyperlinks if h.get("uri")]
            # The name is the largest text near the top. Small caps mix two sizes, so join by position.
            top = [c for c in pdf.pages[0].chars if c["top"] < pdf.pages[0].height * 0.25 and c["text"].strip()]
            big = ""
            if top:
                lead = max(top, key=lambda c: c["size"])
                row = sorted((c for c in top if abs(c["bottom"] - lead["bottom"]) < lead["size"] * 0.3), key=lambda c: c["x0"])
                prev = None
                for c in row:
                    if prev and c["x0"] - prev["x1"] > lead["size"] * 0.18:
                        big += " "
                    big += c["text"]
                    prev = c
    except ResumeError:
        raise
    except Exception as e:
        raise ResumeError("This PDF could not be opened. It may be damaged or password protected.") from e
    if len(text.strip()) < 80:
        raise ResumeError("No text found in this PDF. It looks like a scan; export it from Word, Docs or LaTeX instead.")
    return text, links, big


def _read_docx(data: bytes):
    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as e:
        raise ResumeError("This DOCX file could not be opened.") from e
    lines = []
    for block in d.iter_inner_content():
        if isinstance(block, docx.table.Table):
            for row in block.rows:
                cells = []
                for c in row.cells:
                    if c.text.strip() and c.text not in cells:
                        cells.append(c.text)
                lines += " | ".join(cells).split("\n")
        else:
            style = (block.style.name or "") if block.style else ""
            lines.append(("• " if "List" in style and block.text.strip() else "") + block.text)
    links = [r.target_ref for r in d.part.rels.values() if "hyperlink" in r.reltype]
    text = "\n".join(lines)
    if len(text.strip()) < 80:
        raise ResumeError("No text found in this document.")
    first = next((x.strip() for x in lines if x.strip()), "")
    return text, links, first


def _sections(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {"header": []}
    cur = "header"
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        probe = line.rstrip(":").strip()
        if len(probe) < 45 and not BULLET.match(line):
            hit = next((n for n, pat in HEADINGS.items() if re.fullmatch(pat, probe, re.I)), None)
            if hit:
                cur = hit
                out.setdefault(cur, [])
                continue
        out.setdefault(cur, []).append(line)
    return out


def _fix_name(raw: str) -> str:
    name = re.sub(r"[^A-Za-z.' \-]", "", raw).strip()
    return name.title() if name.isupper() or name.islower() else name


def _items(lines: list[str], kind: str) -> list[dict]:
    """Group lines into entries. A header line has a date range or a ' | ' divider."""
    entries, cur, in_tech = [], None, False
    for line in lines:
        bullet = bool(BULLET.match(line))
        body = BULLET.sub("", line).strip()
        m = RANGE.search(body)
        tech = re.match(r"(technolog\w*|tech stack|tools?)[^:]{0,25}:\s*(.*)", body, re.I)
        if tech and cur:
            cur["tech"], in_tech = tech.group(2), True
            continue
        if not bullet and (m or (" | " in body and len(body) < 170)):
            head = body[:m.start()].strip(" |,-–") if m else body
            parts = [p.strip() for p in head.split(" | ") if p.strip()]
            cur = {"title": parts[0] if parts else head, "rest": parts[1:], "dates": "", "details": [], "tech": ""}
            if m:
                cur["dates"] = re.sub(r"\bMMM\s*", "", f"{m.group(1)} – {m.group(2) or 'Present'}")
                cur["open_range"] = not m.group(2)
            entries.append(cur)
            in_tech = False
            continue
        if cur is None:
            cur = {"title": body, "rest": [], "dates": "", "details": [], "tech": ""}
            entries.append(cur)
            continue
        if cur.get("open_range") and re.search(r"\b(present|current)$", body, re.I) and len(body.split()) <= 5:
            extra = re.sub(r"\b(present|current)$", "", body, flags=re.I).strip()
            cur["title"] = (cur["title"] + " " + extra.split(" ")[0]).strip() if extra else cur["title"]
            cur["open_range"] = False
            continue
        if in_tech and not bullet:
            cur["tech"] += " " + body
            continue
        in_tech = False
        prev = cur["details"][-1] if cur["details"] else ""
        if bullet or not prev or (prev.endswith(".") and body[:1].isupper()):
            cur["details"].append(body)
        else:
            cur["details"][-1] = prev + " " + body
    out = []
    for e in entries:
        if kind == "experience" and out and not e["dates"] and re.match(r"(research |conference |workshop |journal )?(paper|publication|thesis|preprint)\b", e["title"], re.I):
            # Work done inside the job above, not a job of its own: keep it there with its venue and status.
            out[-1]["details"] += "\n" + "\n".join([e["title"] + (f" ({', '.join(e['rest'])})" if e["rest"] else ""), *e["details"]])
            continue
        item = {"title": e["title"], "dates": e["dates"], "details": "\n".join(e["details"])}
        if kind == "projects":
            link = next((p for p in e["rest"] if re.search(r"\w+\.\w+/", p)), "")
            item |= {"link": _url(link) if link else "", "tech": e["tech"]}
        else:
            item["company"] = e["rest"][0] if e["rest"] else ""
        out.append(item)
    return out


def _url(u: str) -> str:
    u = re.sub(r"[?&]utm_[^\s]*", "", u.strip().rstrip("/,;"))
    return u if u.startswith("http") else "https://" + u


def _split_outside_parens(s: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for ch in s:
        depth += (ch == "(") - (ch == ")")
        if ch in ",;•" and depth <= 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return [x.strip(" .") for x in out + [cur] if x.strip(" .")]


def _skills(lines: list[str]) -> dict:
    groups: list[list[str]] = []
    for line in lines:
        body = BULLET.sub("", line)
        m = re.match(r"([A-Z][^:]{1,45}?)\s*:\s*(.*)", body)
        if m:
            groups.append([m.group(1), m.group(2)])
        elif groups:
            groups[-1][1] += " " + body
        else:
            groups.append(["Skills", body])
    out = {"languages": [], "frameworks": [], "skills": []}
    for label, text in groups:
        if re.search(r"\bsoft\b|interest|hobb", label, re.I) or (re.fullmatch(r"(spoken )?languages", label, re.I) and not sk.extract(text)):
            continue
        for item in _split_outside_parens(text):
            if len(item) > 110:
                continue
            cats = {sk.category(c) for c in sk.canonical(item)}
            exact = item.lower() in {n.lower() for n in sk.SKILLS}
            if cats == {"language"} and exact:
                key = "languages"
            elif cats & {"framework", "database", "infra"} or item.lower() in {"pytorch", "tensorflow", "scikit-learn", "opencv", "langchain", "langgraph", "pandas", "numpy", "matplotlib", "keras"}:
                key = "frameworks"
            else:
                key = "skills"
            if item.lower() not in {x.lower() for v in out.values() for x in v}:
                out[key].append(item)
    return out


def parse_rules(text: str, links: list[str], big: str) -> dict:
    data, sec = empty(), _sections(text)
    header = "\n".join(sec["header"][:8])
    data["full_name"] = _fix_name(big) if 2 <= len(big.split()) <= 5 and not re.search(r"\d|@", big) else _fix_name(sec["header"][0] if sec["header"] else "")
    if m := re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text):
        data["email"] = m.group()
    if m := re.search(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)|\+\d{1,3}[\s-]?\d[\d\s-]{7,13}\d", header or text):
        data["phone"] = re.sub(r"^\+?91[\s-]?(?=\d{5}[\s-]?\d{5}$)", "+91 ", m.group()).strip()
    found = links + re.findall(r"(?:https?://)?(?:www\.)?(?:github\.com|linkedin\.com/in|leetcode\.com)/[\w\-/%.]+", text)
    for u in found:
        u = _url(u)
        if re.search(r"linkedin\.com/in/", u) and not data["linkedin"]:
            data["linkedin"] = u.split("?")[0]
        elif m := re.match(r"https?://(?:www\.)?github\.com/([\w-]+)", u):
            data["github"] = data["github"] or f"https://github.com/{m.group(1)}"
        elif "leetcode.com" in u or "codeforces.com/profile" in u:
            data["leetcode"] = data["leetcode"] or u
        elif re.match(r"https?://[\w.-]+", u) and "mailto" not in u and not data["portfolio"] and re.search(r"github\.io|vercel\.app|netlify\.app|portfolio", u):
            data["portfolio"] = u
    if m := re.search(r"([A-Z][a-zA-Z ]{2,25},\s*(?:India|[A-Z][a-zA-Z ]{2,20}))\s*$", header, re.M):
        data["location"] = re.sub(r"^(LinkedIn|GitHub|Portfolio)\s+", "", m.group(1).strip())
    data["summary"] = " ".join(sec.get("summary", []))
    _education(sec.get("education", []), data)
    data["projects"] = _items(sec.get("projects", []), "projects")
    for p in data["projects"]:
        if not p["link"]:  # match a repo link by name when only the anchor text was printed
            words = set(re.findall(r"[a-z]{4,}", p["title"].lower()))
            p["link"] = next((_url(u) for u in links if re.search(r"github\.com/[^/]+/.+", u) and words & set(re.findall(r"[a-z]{4,}", u.split("/")[-1].lower()))), "")
    data["experience"] = _items(sec.get("experience", []), "experience")
    data |= _skills(sec.get("skills", []))
    lines = _join(sec.get("certifications", []))
    awards = _join(sec.get("achievements", []))
    for x in _join(sec.get("certs_and_achievements", [])):
        (lines if re.search(r"certif|course|simulation|nptel|coursera|udemy", x, re.I) else awards).append(x)
    data |= {"certifications": lines, "achievements": awards, "activities": _join(sec.get("activities", []))}
    return clean(data)


def _join(lines: list[str]) -> list[str]:
    out = []
    bulleted = any(BULLET.match(x) for x in lines)
    for line in lines:
        if out and bulleted and not BULLET.match(line):
            out[-1] += " " + line
        else:
            out.append(BULLET.sub("", line).strip())
    return out


DEGREE = re.compile(r"(B\.?\s?Tech|M\.?\s?Tech|B\.E\.?|B\.?Sc|M\.?Sc|BCA|MCA|Bachelor of [A-Z]\w+(?: [A-Z]\w+)?|Master of [A-Z]\w+(?: [A-Z]\w+)?|Integrated M\.?Tech|Ph\.?D)", re.I)


def _education(lines: list[str], data: dict):
    idx = next((i for i, x in enumerate(lines) if DEGREE.search(x)), None)
    if idx is not None:
        near = lines[max(0, idx - 1): idx + 3]
        line = lines[idx]
        m = DEGREE.search(line)
        data["degree"] = re.sub(r"^bachelor of technology( in)?$", "B.Tech", m.group(1), flags=re.I)
        tail = re.split(r"\||\bCGPA\b|\(|\d", line[m.end():])[0]
        data["branch"] = re.sub(r"^\s*(?:in|[,\-–(])\s*", "", tail).strip(" ,-–")
        head = line if line.index(m.group(1)) > 5 else (near[0] if idx else line)
        data["college"] = RANGE.sub("", head.split("|")[0]).strip(" ,")
        joined = " ".join(near)
        if g := re.search(r"(?:CGPA|GPA)\s*[:\-]?\s*(\d{1,2}(?:\.\d+)?)", joined, re.I):
            data["cgpa"] = g.group(1)
        if r := next((RANGE.search(x) for x in near if RANGE.search(x)), None):
            years = [int(y) for y in re.findall(r"(?:19|20)\d\d", r.group())]
            if len(years) == 2:
                data["graduation_year"] = str(years[1])
        if not data["graduation_year"] and (g := re.search(r"(?:graduat\w*|expected)\D{0,15}((?:20)\d\d)", joined, re.I)):
            data["graduation_year"] = g.group(1)
    # Scores can sit on the same line as the class or on the next one.
    for i, line in enumerate(lines):
        for key, pat in (("twelfth", r"class (?:xii|12)\b|higher secondary|\b12th\b|intermediate"), ("tenth", r"class (?:x|10)\b|(?<!higher )secondary education|\b10th\b|matriculation")):
            if not data[key] and re.search(pat, line, re.I):
                if g := re.search(r"(\d{2}(?:\.\d+)?\s?%)", " ".join(lines[i:i + 2])) or re.search(r"((?:CGPA|GPA)\s*:?\s*\d{1,2}(?:\.\d+)?)", " ".join(lines[i:i + 2])):
                    data[key] = g.group(1)
    year, sem = study_position(data["degree"], data["graduation_year"])
    data["year"], data["semester"] = year, sem


def study_position(degree: str, graduation_year: str, today: date | None = None) -> tuple[str, str]:
    """Year and semester worked out from the graduation year (session starts in July or August)."""
    if not str(graduation_year).isdigit():
        return "", ""
    today = today or date.today()
    length = 4 if re.search(r"b\.?\s?tech|b\.e|bachelor of (tech|eng)", degree, re.I) else 2 if re.search(r"^m|master", degree, re.I) else 3
    months = (today.year - (int(graduation_year) - length)) * 12 + today.month - 8
    if months < 0 or months >= length * 12:
        return "", ""
    year = months // 12 + 1
    semester = year * 2 - (1 if 8 <= today.month <= 12 else 0)
    return {1: "1st", 2: "2nd", 3: "3rd", 4: "4th", 5: "5th"}[year] + " year", str(semester)


def health_check(text: str, data: dict) -> list[str]:
    out = []
    if re.search(r"\bMMM\b", text):
        out.append('The resume still has the placeholder "MMM" where months should be. Recruiters will see it, so fix the dates before using this version.')
    if re.search(r"lorem ipsum|\[your |<your |xxxx", text, re.I):
        out.append("The resume contains template placeholder text.")
    for key, name in (("email", "an email address"), ("phone", "a phone number"), ("graduation_year", "your graduation year"), ("location", "your current location, which many forms ask for")):
        if not data.get(key):
            out.append(f"Could not find {name}. Add it in My Profile.")
    if not data.get("projects"):
        out.append("No projects were recognised. Check that the section is headed Projects.")
    if len(text.split()) > 1100:
        out.append("This resume is long for an internship application. One page is the usual expectation.")
    return out


def _norm(v):
    if isinstance(v, dict):
        return re.sub(r"\W+", "", v.get("title", "").lower())[:40]
    return re.sub(r"https?://(www\.)?", "", re.sub(r"\s+", " ", str(v)).strip().lower())


def diff(old: dict, new: dict) -> list[dict]:
    """What changed from `old` to `new`, field by field. Blank new values are never treated as removals."""
    changes = []
    for key, value in new.items():
        before = old.get(key) or ([] if isinstance(value, list) else "")
        if isinstance(value, list):
            a, b = {_norm(x): x for x in before}, {_norm(x): x for x in value}
            added = [b[k] for k in b if k not in a]
            removed = [a[k] for k in a if k not in b]
            edited = [b[k] for k in b if k in a and isinstance(b[k], dict) and {x: y for x, y in b[k].items() if y} != {x: y for x, y in a[k].items() if y and b[k].get(x)}]
            if value and (added or removed or edited):
                changes.append({"field": key, "added": added, "removed": removed, "edited": edited})
        elif value and _norm(value) != _norm(before):
            changes.append({"field": key, "before": before, "after": value})
    return changes
