"""Finds internships, reads them, removes duplicates and scores them."""
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_config
from ..db import session
from ..models import Application, Job, now
from ..net import UnsafeURL, check_url, manual_only
from ..sources import feeds
from ..sources.boards import DEFAULT_BOARDS
from . import llm, matching, store

log = logging.getLogger(__name__)
_running = threading.Lock()
INDIA = re.compile(r"\b(india|apac|karnataka|maharashtra|telangana|tamil nadu|haryana|uttar pradesh|odisha|west bengal|kerala|gujarat|rajasthan|" + matching.CITIES + r")\b", re.I)


def location_ok(location: str, mode: str, wanted: list[str]) -> bool:
    if not wanted:
        return True
    for w in wanted:
        if w.lower() == "remote":
            # Remote counts when it is open to India or not tied to any place.
            rest = re.sub(r"(?i)remote|anywhere|worldwide|global|[^a-z]", "", location.lower())
            if (mode == "Remote" or "remote" in location.lower()) and (not rest or INDIA.search(location)):
                return True
        elif w.lower() == "india":
            if INDIA.search(location):
                return True
        elif w.lower() in location.lower() or (w.lower(), True) in ((a, b in location.lower()) for a, b in (("bangalore", "bengaluru"), ("bengaluru", "bangalore"), ("gurgaon", "gurugram"), ("gurugram", "gurgaon"))):
            return True
    return False


def role_ok(title: str, roles: list[str]) -> bool:
    fam = matching.family(title)
    want = set().union(*(matching.family(r) for r in roles)) if roles else set()
    return bool(fam) and (not want or any(f in want or max([matching.NEAR.get(w, {}).get(f, 0) for w in want], default=0) >= .5 for f in fam))


def _alike(a: str, b: str) -> bool:
    words = lambda t: set(re.findall(r"[a-z]{2,}", t.lower())) - {"intern", "internship", "the", "and", "for", "of", "remote", "india"}
    w1, w2 = words(a), words(b)
    return bool(w1 and w2) and len(w1 & w2) / len(w1 | w2) >= .6


def add_job(db: Session, raw: dict, analysis: dict | None = None) -> tuple[Job, bool]:
    """Insert one internship, or return the one already stored. The bool says whether it is new."""
    title, company = raw["title"].strip()[:300], raw["company"].strip()[:200]
    fp = matching.fingerprint(title, company, raw.get("location", ""))
    existing = db.scalar(select(Job).where(Job.fingerprint == fp))
    if not existing and raw.get("url"):  # same link counts only for the same role: many companies list every opening on one page
        existing = next((j for j in db.scalars(select(Job).where(Job.url == raw["url"])) if _alike(j.title, title)), None)
    if existing:
        if raw.get("deadline") and not existing.deadline:
            existing.deadline = raw["deadline"]
        return existing, False
    text = matching.plain(raw.get("description", ""))[:30000]
    a = analysis or matching.read_description(title, text, raw.get("location", ""))
    deadline = raw.get("deadline") or (date.fromisoformat(a["deadline"]) if a.get("deadline") else None)
    job = Job(fingerprint=fp, title=title, company=company, location=(raw.get("location") or "")[:300], work_mode=raw.get("work_mode") or a["work_mode"],
              paid=True if raw.get("stipend") else a["paid"], stipend=(raw.get("stipend") or a["stipend"])[:120], duration=a["duration"][:80], duration_months=a["duration_months"],
              deadline=deadline, description=text, url=raw.get("url", ""), apply_url=raw.get("apply_url") or raw.get("url", ""), source=raw.get("source", "Added by you"),
              posted_at=raw.get("posted_at"), analysis=a)
    db.add(job)
    db.flush()
    return job, True


def rescore(db: Session, jobs: list[Job] | None = None) -> int:
    """Recalculate scores from the current master profile. Runs after every profile change."""
    profile, roles = store.get_profile(db).data, store.get_setting(db, "search")["roles"]
    jobs = jobs if jobs is not None else list(db.scalars(select(Job)))
    for j in jobs:
        m = matching.score(j.title, j.analysis or {}, profile, roles, j.deadline)
        j.match, j.score, j.recommendation = m, m["score"], m["recommendation"]
    db.commit()
    return len(jobs)


def improve_with_ai(db: Session, job: Job) -> bool:
    if (job.analysis or {}).get("read_by") == "ai" or not job.description:
        return False
    a = matching.read_with_ai(job.title, job.description, job.analysis)
    job.analysis = a
    job.stipend, job.duration = job.stipend or a["stipend"], job.duration or a["duration"]
    if a["deadline"] and not job.deadline:
        job.deadline = date.fromisoformat(a["deadline"])
    rescore(db, [job])
    return True


def boards(search: dict) -> list[tuple[str, str, str]]:
    lines = search["boards"] if search["boards"] is not None else DEFAULT_BOARDS
    return [b for b in map(feeds.parse_board, lines) if b]


def run(trigger: str = "manual") -> dict:
    """One full search. Returns a report that the Find Internships page shows source by source."""
    if not _running.acquire(blocking=False):
        return {"busy": True}
    try:
        with session() as db:
            store.set_setting(db, "state", {"search_running": True, "search_started": now().isoformat()})
            search = store.get_setting(db, "search")
        report = _collect(search)
        with session() as db:
            new_ids = []
            for raw in report.pop("items"):
                job, new = add_job(db, raw)
                if new:
                    new_ids.append(job.id)
            db.commit()
            rescore(db)
            new_jobs = [db.get(Job, i) for i in new_ids]
            if llm.available():
                for j in sorted((j for j in new_jobs if j.score >= 50), key=lambda j: -j.score)[:12]:
                    try:
                        improve_with_ai(db, j)
                    except llm.LLMError as e:
                        report["sources"].append({"name": "AI reading", "ok": False, "found": 0, "message": str(e)})
                        break
            report |= {"new": len(new_ids), "finished": now().isoformat(), "trigger": trigger}
            sched = store.get_setting(db, "schedule")
            good = sorted((j for j in new_jobs if j.score >= sched["min_notify_score"] and not j.match["blockers"]), key=lambda j: -j.score)
            report["strong"] = len(good)
            if good and sched["notify_matches"]:
                lines = "\n".join(f"{j.score}%  {j.title}, {j.company}" for j in good[:8])
                store.notify(db, f"matches:{report['finished']}", "match", f"{len(good)} new strong {'match' if len(good) == 1 else 'matches'}", lines, "/find/")
            store.set_setting(db, "state", {"search_running": False, "last_search": report})
        return report
    except Exception as e:
        log.exception("Search failed")
        with session() as db:
            store.set_setting(db, "state", {"search_running": False, "last_search": {"finished": now().isoformat(), "new": 0, "strong": 0, "checked": 0, "trigger": trigger,
                                            "sources": [{"name": "Search", "ok": False, "found": 0, "message": f"Stopped by an error: {type(e).__name__}. See the log window."}]}})
        raise
    finally:
        _running.release()


def _collect(search: dict) -> dict:
    sources, kept, checked = [], [], 0
    oldest = date.today() - timedelta(days=search["max_age_days"])

    def keep(j):
        return ((not search["internships_only"] or matching.is_internship(j["title"], j.get("kind", ""))) and role_ok(j["title"], search["roles"])
                and location_ok(j.get("location", ""), j.get("work_mode", ""), search["locations"]) and not (j.get("posted_at") and j["posted_at"] < oldest)
                and not (j.get("deadline") and j["deadline"] < date.today()))

    def attempt(name, fn, *args):
        for n in range(2):
            try:
                with feeds.client() as c:
                    return name, fn(c, *args), ""
            except httpx.HTTPStatusError as e:
                code = e.response.status_code
                if code in (429, 500, 502, 503) and n == 0:
                    time.sleep(3)
                    continue
                return name, [], "This board no longer exists. Remove it in Settings." if code == 404 else f"The site answered with error {code}."
            except httpx.HTTPError:
                return name, [], "Could not connect."
            except (KeyError, TypeError, ValueError) as e:
                log.warning("%s: unexpected format (%s)", name, e)
                return name, [], "The site changed its format."
        return name, [], "The site is busy."

    tasks = []
    if search["himalayas"]:
        tasks.append(("Himalayas", feeds.himalayas))
    if search["arbeitnow"]:
        tasks.append(("Arbeitnow", feeds.arbeitnow))
    cfg = get_config()
    if search["adzuna"] and cfg.adzuna_app_id and cfg.adzuna_app_key:
        tasks.append(("Adzuna", feeds.adzuna, search["roles"]))
    tasks += [(company, feeds.BOARD_READERS[p], board, company) for p, board, company in boards(search)]
    with ThreadPoolExecutor(6) as pool:
        for name, items, error in pool.map(lambda t: attempt(*t), tasks):
            good = [j for j in items if keep(j)]
            checked += len(items)
            kept += good
            sources.append({"name": name, "ok": not error, "found": len(good), "message": error})
    return {"items": kept, "checked": checked, "sources": sources}


# ---------------------------------------------------------------- internships you add yourself

def from_link(url: str) -> dict:
    """Read one public job page. Uses the structured data most career pages include for search engines."""
    if name := manual_only(url):
        raise UnsafeURL(f"{name} does not allow apps to read its pages. Open the page yourself, copy the description and paste it here.")
    for _ in range(5):  # follow redirects by hand so every hop is checked
        check_url(url)
        r = httpx.get(url, headers={**feeds.HEADERS, "Accept": "text/html"}, timeout=30, follow_redirects=False)
        if not r.is_redirect:
            break
        url = str(r.next_request.url)
    if r.status_code != 200 or len(r.content) > 5_000_000:
        raise UnsafeURL(f"The page could not be read (error {r.status_code}). Paste the description instead.")
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except ValueError:
            continue
        for d in data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []:
            if isinstance(d, dict) and d.get("@type") == "JobPosting":
                loc = d.get("jobLocation") or {}
                loc = (loc[0] if loc else {}) if isinstance(loc, list) else loc
                adr = loc.get("address") or {}
                place = ", ".join(str(adr[k]) for k in ("addressLocality", "addressRegion", "addressCountry") if isinstance(adr.get(k), str)) if isinstance(adr, dict) else str(adr)
                org = d.get("hiringOrganization")
                return {"title": str(d.get("title", "")), "company": str(org.get("name", "") if isinstance(org, dict) else org or ""), "location": place or ("Remote" if d.get("jobLocationType") else ""),
                        "work_mode": "Remote" if d.get("jobLocationType") == "TELECOMMUTE" else "", "description": matching.plain(str(d.get("description", ""))), "url": url, "apply_url": url, "deadline": feeds._day(d.get("validThrough"))}
    for t in soup(["script", "style", "nav", "footer", "header"]):
        t.decompose()
    og = soup.find("meta", property="og:title")
    title = (og.get("content") if og else None) or (soup.title.string if soup.title else "") or ""
    text = matching.plain(str(soup.body or soup))
    if len(text) < 200:
        raise UnsafeURL("This page builds its text in the browser, so it could not be read. Paste the description instead.")
    return {"title": title.strip()[:200], "company": "", "location": "", "description": text, "url": url, "apply_url": url}


def search_links(roles: list[str], locations: list[str]) -> list[dict]:
    """Ready-made searches for the sites the app may not read."""
    role = re.sub(r"(?i)\s+intern(ship)?$", "", roles[0]) if roles else "AI/ML"
    q = quote_plus(f"{role} intern")
    slug = re.sub(r"[^a-z0-9]+", "-", role.lower()).strip("-")
    return [{"name": "LinkedIn", "url": f"https://www.linkedin.com/jobs/search/?keywords={q}&location=India&f_TPR=r604800"},
            {"name": "Internshala", "url": f"https://internshala.com/internships/keywords-{quote_plus(role)}/"},
            {"name": "Wellfound", "url": "https://wellfound.com/jobs"}, {"name": "Naukri", "url": f"https://www.naukri.com/{slug}-internship-jobs"},
            {"name": "Indeed", "url": f"https://in.indeed.com/jobs?q={q}&l=India&fromage=7"}, {"name": "Unstop", "url": f"https://unstop.com/internships?searchTerm={quote_plus(role)}"}]


def similar_applications(db: Session, job: Job) -> list[Application]:
    """Earlier applications to the same company for a near-identical role or the same form."""
    norm = lambda c: re.sub(r"[^a-z0-9]", "", c.lower())
    out = []
    for a in db.scalars(select(Application).where(Application.job_id != job.id, Application.applied_at.is_not(None))):
        same_form = job.apply_url and a.job.apply_url == job.apply_url
        same_company = norm(a.job.company) == norm(job.company)
        if same_company and (same_form or _alike(job.title, a.job.title)) or same_form and _alike(job.title, a.job.title):
            out.append(a)
    return out
