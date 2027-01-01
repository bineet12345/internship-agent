import re
import threading
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Application, Job, Letter
from ..net import UnsafeURL, manual_only, trust_key
from ..services import automation, discovery, letters, llm, matching, resumes, scheduler, store

router = APIRouter(prefix="/api", tags=["internships"])


def job_out(j: Job, full=False) -> dict:
    m = j.match or {}
    out = {"id": j.id, "title": j.title, "company": j.company, "location": j.location, "work_mode": j.work_mode, "paid": j.paid, "stipend": j.stipend, "duration": j.duration,
           "duration_months": j.duration_months, "deadline": j.deadline, "url": j.url, "apply_url": j.apply_url, "source": j.source, "posted_at": j.posted_at, "score": j.score,
           "recommendation": j.recommendation, "dismissed": j.dismissed, "found_at": j.found_at, "required": m.get("required", []), "blockers": m.get("blockers", []), "missing": m.get("missing", []),
           "manual_only": manual_only(j.apply_url), "application": {"id": j.application.id, "status": j.application.status, "agent_state": j.application.agent_state} if j.application else None}
    if full:
        out |= {"description": j.description, "match": m, "read_by": (j.analysis or {}).get("read_by"), "ai": llm.available(), "trust_key": trust_key(j.apply_url)}
    return out


def find(db: Session, jid: int) -> Job:
    if not (j := db.get(Job, jid)):
        raise HTTPException(404, "That internship no longer exists.")
    return j


@router.get("/jobs")
def jobs(q: str = "", mode: str = "", location: str = "", paid: str = "", max_months: int = 0, skill: str = "", company: str = "", closes_within: int = 0, min_score: int = 0,
         sort: str = "score", show: str = "open", db: Session = Depends(get_db)):
    rows = []
    for j in db.scalars(select(Job)):
        if (show == "hidden") != bool(j.dismissed) or (show == "open" and j.deadline and j.deadline < date.today()):
            continue
        if q and not all(w in f"{j.title} {j.company} {j.location} {j.description}".lower() for w in q.lower().split()):
            continue
        if mode and j.work_mode != mode or location and location.lower() not in j.location.lower() or company and company.lower() not in j.company.lower():
            continue
        if paid == "yes" and j.paid is not True or paid == "no" and j.paid is not False or max_months and (not j.duration_months or j.duration_months > max_months):
            continue
        if skill and not set(matching.sk.canonical(skill)) & set((j.analysis or {}).get("required", []) + (j.analysis or {}).get("preferred", [])):
            continue
        if closes_within and not (j.deadline and (j.deadline - date.today()).days <= closes_within) or j.score < min_score:
            continue
        rows.append(j)
    keys = {"score": lambda j: (-j.score, -j.id), "newest": lambda j: (-(j.posted_at or j.found_at.date()).toordinal(), -j.score), "deadline": lambda j: (j.deadline or date.max, -j.score)}
    rows.sort(key=keys.get(sort, keys["score"]))
    return {"total": len(rows), "jobs": [job_out(j) for j in rows[:400]]}


@router.get("/search/state")
def search_state(db: Session = Depends(get_db)):
    st, s = store.get_setting(db, "state"), store.get_setting(db, "search")
    return {"running": bool(st.get("search_running")), "last": st.get("last_search"), "links": discovery.search_links(s["roles"], s["locations"]), "boards": len(discovery.boards(s)),
            "has_profile": any(store.get_profile(db).data.values())}


@router.post("/search/run")
def run_search(db: Session = Depends(get_db)):
    if store.get_setting(db, "state").get("search_running"):
        raise HTTPException(409, "A search is already running.")
    store.set_setting(db, "state", {"search_running": True})
    threading.Thread(target=scheduler.search_then_prepare, args=("manual",), daemon=True).start()
    return {"ok": True}


class NewJob(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    company: str = Field(min_length=1, max_length=200)
    location: str = ""
    description: str = ""
    url: str = ""
    apply_url: str = ""
    deadline: date | None = None


class Link(BaseModel):
    url: str


def _http(url: str) -> str:
    url = url.strip()
    if url and not re.match(r"https?://", url):
        raise HTTPException(422, "Links must start with https://")
    return url


@router.post("/jobs/read-link")
def read_link(body: Link):
    try:
        return discovery.from_link(body.url.strip())
    except UnsafeURL as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:
        raise HTTPException(422, "The page could not be read. Paste the description instead.") from e


@router.post("/jobs")
def add(body: NewJob, db: Session = Depends(get_db)):
    d = body.model_dump()
    d["url"], d["apply_url"] = _http(d["url"]), _http(d["apply_url"])
    job, new = discovery.add_job(db, {**d, "source": manual_only(d["url"]) or "Added by you"})
    if new:
        db.commit()
        discovery.rescore(db, [job])
    return {"job": job_out(job, True), "duplicate": not new}


@router.get("/jobs/{jid}")
def one(jid: int, db: Session = Depends(get_db)):
    j = find(db, jid)
    r = resumes.choose(db, j)
    return job_out(j, True) | {"best_resume": {"id": r.id, "label": r.label} if r else None, "similar": [{"id": a.id, "title": a.job.title, "company": a.job.company, "applied_at": a.applied_at} for a in discovery.similar_applications(db, j)]}


class JobChange(BaseModel):
    apply_url: str | None = None
    deadline: date | None = None
    dismissed: bool | None = None


@router.patch("/jobs/{jid}")
def edit(jid: int, body: JobChange, db: Session = Depends(get_db)):
    j = find(db, jid)
    sent = body.model_dump(exclude_unset=True)
    if "apply_url" in sent:
        new = _http(sent["apply_url"] or "")
        if new != j.apply_url and j.application and j.application.plan:
            j.application.plan, j.application.agent_state, j.application.agent_message = None, "idle", "The link changed, so prepare it again."
        j.apply_url = new
    if "deadline" in sent:
        j.deadline = sent["deadline"]
    if "dismissed" in sent:
        j.dismissed = bool(sent["dismissed"])
    db.commit()
    discovery.rescore(db, [j])
    return job_out(j, True)


@router.post("/jobs/{jid}/ai")
def ai(jid: int, db: Session = Depends(get_db)):
    j = find(db, jid)
    try:
        discovery.improve_with_ai(db, j)
    except llm.LLMError as e:
        raise HTTPException(503, str(e)) from e
    return job_out(j, True)


@router.post("/jobs/{jid}/start")
def start(jid: int, db: Session = Depends(get_db)):
    return {"application_id": automation.start_application(db, find(db, jid)).id}


# ---- cover letters ----

def letter_out(x: Letter) -> dict:
    return {"id": x.id, "job_id": x.job_id, "title": x.job.title, "company": x.job.company, "body": x.body, "written_by": x.written_by, "warnings": x.warnings, "created_at": x.created_at}


@router.get("/letters")
def all_letters(db: Session = Depends(get_db)):
    used = set(db.scalars(select(Application.letter_id).where(Application.letter_id.is_not(None))))
    return [letter_out(x) | {"attached": x.id in used} for x in db.scalars(select(Letter).order_by(Letter.id.desc()))]


class Write(BaseModel):
    instruction: str = Field("", max_length=400)


@router.post("/jobs/{jid}/letter")
def write_letter(jid: int, body: Write, db: Session = Depends(get_db)):
    j, p = find(db, jid), store.get_profile(db).data
    if not p["full_name"] or not (p["projects"] or p["experience"]):
        raise HTTPException(422, "Add your name and at least one project to My Profile first. The letter is written only from those facts.")
    x = letters.write(db, j, p, body.instruction)
    if j.application and not j.application.applied_at:
        j.application.letter_id = x.id
        db.commit()
    return letter_out(x)


class Body(BaseModel):
    body: str = Field(min_length=20, max_length=8000)


def find_letter(db, lid) -> Letter:
    if not (x := db.get(Letter, lid)):
        raise HTTPException(404, "That letter no longer exists.")
    return x


@router.put("/letters/{lid}")
def edit_letter(lid: int, body: Body, db: Session = Depends(get_db)):
    """Saves your edit as a new version, so a letter already sent is never rewritten in the history."""
    old = find_letter(db, lid)
    x = Letter(job_id=old.job_id, body=body.body.strip(), written_by="edited", warnings=letters.check(body.body, store.get_profile(db).data, old.job))
    db.add(x)
    db.flush()
    app = old.job.application
    if app and app.letter_id == old.id and not app.applied_at:
        app.letter_id = x.id
    db.commit()
    return letter_out(x)


@router.post("/letters/{lid}/attach")
def attach(lid: int, db: Session = Depends(get_db)):
    x = find_letter(db, lid)
    app = automation.start_application(db, x.job)
    if app.applied_at:
        raise HTTPException(409, "This application was already sent.")
    app.letter_id = x.id
    store.log_event(db, app, "letter", "Cover letter attached")
    db.commit()
    return {"application_id": app.id}


@router.get("/letters/{lid}/pdf")
def letter_pdf(lid: int, db: Session = Depends(get_db)):
    x = find_letter(db, lid)
    name = re.sub(r"[^A-Za-z0-9]+", "_", f"Cover_Letter_{x.job.company}").strip("_")
    return Response(letters.pdf(x.body, store.get_profile(db).data), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})
