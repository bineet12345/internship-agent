"""Readers for the public job feeds. Each returns plain dicts; nothing here needs a login.

Only endpoints their owners publish for listing jobs are used:
Greenhouse Job Board API, Lever Postings API, Ashby Job Posting API, Himalayas, Arbeitnow, Adzuna (free key).
"""
import re
from datetime import date, datetime, timezone

import httpx

from ..config import get_config

HEADERS = {"User-Agent": "internship-agent/1.0 (personal use)", "Accept": "application/json"}


def client() -> httpx.Client:
    return httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True)


def _day(v) -> date | None:
    try:
        if isinstance(v, (int, float)) or (isinstance(v, str) and v.isdigit()):
            n = float(v)
            return datetime.fromtimestamp(n / 1000 if n > 1e11 else n, timezone.utc).date()
        return date.fromisoformat(str(v)[:10])
    except (ValueError, TypeError, OSError):
        return None


def greenhouse(c: httpx.Client, board: str, company: str) -> list[dict]:
    r = c.get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs", params={"content": "true"})
    r.raise_for_status()
    return [{"title": j["title"], "company": company, "location": (j.get("location") or {}).get("name", ""), "description": j.get("content", ""),
             "url": j["absolute_url"], "apply_url": j["absolute_url"], "source": "Greenhouse", "posted_at": _day(j.get("first_published") or j.get("updated_at")),
             "deadline": _day(j.get("application_deadline")),
             "kind": " ".join(str(m.get("value")) for m in j.get("metadata") or [] if "type" in str(m.get("name")).lower())} for j in r.json().get("jobs", [])]


def lever(c: httpx.Client, board: str, company: str) -> list[dict]:
    r = c.get(f"https://api.lever.co/v0/postings/{board}", params={"mode": "json"})
    r.raise_for_status()
    out = []
    for j in r.json():
        cat = j.get("categories") or {}
        lists = "".join(f"\n<h3>{x.get('text', '')}</h3><ul>{x.get('content', '')}</ul>" for x in j.get("lists") or [])
        out.append({"title": j["text"], "company": company, "location": cat.get("location") or "", "kind": cat.get("commitment") or "",
                    "description": (j.get("description") or "") + lists + (j.get("additional") or ""), "url": j["hostedUrl"], "apply_url": j.get("applyUrl") or j["hostedUrl"],
                    "source": "Lever", "posted_at": _day(j.get("createdAt")), "work_mode": {"remote": "Remote", "hybrid": "Hybrid", "on-site": "On-site"}.get(j.get("workplaceType") or "", "")})
    return out


def ashby(c: httpx.Client, board: str, company: str) -> list[dict]:
    r = c.get(f"https://api.ashbyhq.com/posting-api/job-board/{board}", params={"includeCompensation": "true"})
    r.raise_for_status()
    return [{"title": j["title"], "company": company, "location": ", ".join([j.get("location") or ""] + [s.get("location", "") for s in j.get("secondaryLocations") or []]).strip(", "),
             "kind": j.get("employmentType") or "", "description": j.get("descriptionHtml") or j.get("descriptionPlain") or "", "url": j["jobUrl"], "apply_url": j.get("applyUrl") or j["jobUrl"],
             "source": "Ashby", "posted_at": _day(j.get("publishedAt")), "work_mode": {"Remote": "Remote", "Hybrid": "Hybrid", "OnSite": "On-site"}.get(j.get("workplaceType") or "", "")}
            for j in r.json().get("jobs", []) if j.get("isListed", True)]


def himalayas(c: httpx.Client) -> list[dict]:
    """Remote internships open to India. Their terms require applying through the Himalayas link."""
    key = get_config().himalayas_api_key
    out, page = [], 1
    while page <= 12:
        r = c.get("https://himalayas.app/jobs/api/search", params={"country": "India", "employment_type": "Intern", "sort": "recent", "page": page},
                  headers={"Authorization": f"Bearer {key}"} if key else {})
        if page > 1 and r.status_code == 429:
            break
        r.raise_for_status()
        d = r.json()
        for j in d.get("jobs", []):
            pay = f"{j.get('currency') or ''} {j['minSalary']}–{j.get('maxSalary') or j['minSalary']} ({j.get('salaryPeriod')})".strip() if j.get("minSalary") else ""
            out.append({"title": j["title"], "company": j["companyName"], "location": "Remote, " + (", ".join(j.get("locationRestrictions") or []) or "Worldwide"), "kind": "Intern", "work_mode": "Remote",
                        "description": j.get("description") or j.get("excerpt") or "", "url": j["applicationLink"], "apply_url": j["applicationLink"], "source": "Himalayas",
                        "posted_at": _day(j.get("pubDate")), "deadline": _day(j.get("expiryDate")), "stipend": pay})
        if page * (d.get("limit") or 20) >= d.get("totalCount", 0) or not d.get("jobs"):
            break
        page += 1
    return out


def arbeitnow(c: httpx.Client) -> list[dict]:
    r = c.get("https://www.arbeitnow.com/api/job-board-api")
    r.raise_for_status()
    return [{"title": j["title"], "company": j["company_name"], "location": ("Remote, " if j.get("remote") else "") + j.get("location", ""), "kind": " ".join(j.get("job_types") or []),
             "description": j.get("description", ""), "url": j["url"], "apply_url": j["url"], "source": "Arbeitnow", "posted_at": _day(j.get("created_at")),
             "work_mode": "Remote" if j.get("remote") else ""} for j in r.json().get("data", [])]


def adzuna(c: httpx.Client, roles: list[str]) -> list[dict]:
    cfg, out = get_config(), []
    for role in roles[:8]:
        r = c.get("https://api.adzuna.com/v1/api/jobs/in/search/1", params={"app_id": cfg.adzuna_app_id, "app_key": cfg.adzuna_app_key, "results_per_page": 50,
                                                                             "what": re.sub(r"/", " ", role), "sort_by": "date"})
        r.raise_for_status()
        for j in r.json().get("results", []):
            out.append({"title": re.sub(r"</?strong>", "", j["title"]), "company": (j.get("company") or {}).get("display_name") or "Unknown company",
                        "location": (j.get("location") or {}).get("display_name", ""), "kind": j.get("contract_time") or "", "description": j.get("description", ""),
                        "url": j["redirect_url"], "apply_url": j["redirect_url"], "source": "Adzuna", "posted_at": _day(j.get("created")),
                        "stipend": f"₹{j['salary_min']:,.0f} a year" if j.get("salary_min") and str(j.get("salary_is_predicted")) != "1" else ""})
    return out


BOARD_READERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}


def parse_board(line: str) -> tuple[str, str, str] | None:
    """Accepts 'greenhouse:groww|Groww' or a pasted careers page address."""
    line = line.strip()
    if m := re.search(r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)", line):
        return "greenhouse", m.group(1), m.group(1).title()
    if m := re.search(r"jobs\.lever\.co/([\w.-]+)", line):
        return "lever", m.group(1), m.group(1).title()
    if m := re.search(r"jobs\.ashbyhq\.com/([\w.%-]+)", line):
        return "ashby", m.group(1), m.group(1).title()
    if m := re.fullmatch(r"(greenhouse|lever|ashby):([\w.%-]+)(?:\|(.+))?", line):
        return m.group(1), m.group(2), (m.group(3) or m.group(2).title()).strip()
    return None
