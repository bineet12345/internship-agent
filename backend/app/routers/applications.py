import copy
import csv
import io
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_config
from ..crypto import decrypt
from ..db import get_db
from ..forms.agent import agent, mark_applied
from ..models import STATUSES, SUBMITTED, Application, Job, Resume, now
from ..net import NEVER_TRUST, host, manual_only, trust_key
from ..services import automation, discovery, resumes, store
from .profile import save_answer

router = APIRouter(prefix="/api/applications", tags=["applications"])
BUSY = {"queued", "working", "submitting"}


def find(db: Session, aid: int) -> Application:
    if not (a := db.get(Application, aid)):
        raise HTTPException(404, "That application no longer exists.")
    return a


def out(a: Application, db: Session | None = None) -> dict:
    j = a.job
    d = {"id": a.id, "job_id": j.id, "title": j.title, "company": j.company, "location": j.location, "score": j.score, "deadline": j.deadline, "url": j.url, "apply_url": j.apply_url, "status": a.status,
         "applied_at": a.applied_at, "follow_up": a.follow_up, "interview_at": a.interview_at, "notes": a.notes, "submitted_by": a.submitted_by, "agent_state": a.agent_state, "agent_message": a.agent_message,
         "resume": {"id": a.resume.id, "label": a.resume.label, "warnings": [w for w in a.resume.warnings if "placeholder" in w]} if a.resume else None, "letter": {"id": a.letter.id, "warnings": a.letter.warnings} if a.letter else None, "updated_at": a.updated_at, "required": (j.match or {}).get("required", [])}
    if db:
        d |= {"plan": a.plan, "events": [{"at": e.at, "kind": e.kind, "message": e.message} for e in a.events], "manual_only": manual_only(j.apply_url), "trust_key": trust_key(j.apply_url),
              "never_trust": host(j.apply_url) in NEVER_TRUST, "blocked": automation.blocked(a, db) if a.agent_state == "review" else None, "description": j.description,
              "trusted_reasons": automation.trusted_reasons(db, a) if store.get_setting(db, "automation")["trusted_enabled"] else None,
              "similar": [{"id": s.id, "title": s.job.title, "company": s.job.company, "applied_at": s.applied_at} for s in discovery.similar_applications(db, j)],
              "resumes": [{"id": r.id, "label": r.label} for r in db.scalars(select(Resume).where(~Resume.archived))], "best_resume": getattr(resumes.choose(db, j), "id", None)}
    return d


@router.get("")
def all_(status: str = "", q: str = "", db: Session = Depends(get_db)):
    rows = db.scalars(select(Application).join(Job).order_by(Application.updated_at.desc()))
    return [out(a) for a in rows if (not status or a.status == status) and (not q or q.lower() in f"{a.job.title} {a.job.company} {a.notes}".lower())]


@router.get("/export.csv")
def export(db: Session = Depends(get_db)):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Company", "Job title", "Status", "Applied on", "Match %", "Resume version", "Cover letter", "URL", "Follow-up", "Notes"])
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t" else v  # stops spreadsheet formulas
    for a in db.scalars(select(Application).order_by(Application.id)):
        w.writerow([safe(x) for x in (a.job.company, a.job.title, a.status, a.applied_at.date() if a.applied_at else "", a.job.score, a.resume.label if a.resume else "", "Yes" if a.letter else "No", a.job.apply_url, a.follow_up or "", a.notes)])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="applications.csv"'})


@router.get("/{aid}")
def one(aid: int, db: Session = Depends(get_db)):
    return out(find(db, aid), db)


class Change(BaseModel):
    status: str | None = None
    notes: str | None = None
    follow_up: date | None = None
    interview_at: datetime | None = None
    applied_at: date | None = None
    resume_id: int | None = None
    letter_id: int | None = None


@router.patch("/{aid}")
def edit(aid: int, body: Change, db: Session = Depends(get_db)):
    a, c = find(db, aid), body.model_dump(exclude_unset=True)
    if "status" in c and c["status"] != a.status:
        if c["status"] not in STATUSES:
            raise HTTPException(422, "Unknown status.")
        store.log_event(db, a, "status", f"{a.status} to {c['status']}")
        if c["status"] in SUBMITTED - {"Rejected"} and not a.applied_at:
            mark_applied(db, a, "me")
        elif c["status"] not in SUBMITTED and a.applied_at:
            a.applied_at, a.submitted_by, a.agent_state = None, "", "idle"  # correcting a mistake
        a.status = c["status"]
        if a.status in ("Rejected", "Selected"):
            a.follow_up = None
    if c.get("interview_at") and c["interview_at"].tzinfo:
        c["interview_at"] = c["interview_at"].astimezone(timezone.utc).replace(tzinfo=None)
    if c.get("applied_at"):
        c["applied_at"] = datetime.combine(c["applied_at"], datetime.min.time())
    if ("resume_id" in c or "letter_id" in c) and a.applied_at:
        raise HTTPException(409, "This was already sent, so its resume and letter cannot change.")
    for k in ("notes", "follow_up", "interview_at", "resume_id", "letter_id", "applied_at"):
        if k in c:
            setattr(a, k, c[k])
    a.updated_at = now()
    db.commit()
    db.refresh(a)
    return out(a, db)


@router.delete("/{aid}")
def remove(aid: int, db: Session = Depends(get_db)):
    a = find(db, aid)
    if a.agent_state in BUSY:
        raise HTTPException(409, "The agent is working on this. Stop it first.")
    db.delete(a)
    db.commit()
    return {"ok": True}


def _ready(db: Session, a: Application):
    if store.is_paused(db):
        raise HTTPException(409, "Automation is paused. Resume it to continue.")
    if a.applied_at:
        raise HTTPException(409, "You have already applied to this internship.")
    if a.agent_state in BUSY:
        raise HTTPException(409, "The agent is already working on this.")


@router.post("/{aid}/prepare")
def prepare(aid: int, db: Session = Depends(get_db)):
    a = find(db, aid)
    _ready(db, a)
    automation.queue(db, a, "prepare", "Waiting for the agent")
    return out(a, db)


class Answers(BaseModel):
    answers: dict[str, str]  # field key -> value; "" clears it
    remember: list[str] = []


@router.put("/{aid}/answers")
def answers(aid: int, body: Answers, db: Session = Depends(get_db)):
    """Your edits. They replace the agent's answer and are used when the form is filled again."""
    a = find(db, aid)
    if not a.plan or a.agent_state in BUSY:
        raise HTTPException(409, "Wait until the agent has finished.")
    plan = copy.deepcopy(a.plan)
    fields = {f["key"]: f for s in plan["steps"] for f in s["fields"]}
    for key, value in body.answers.items():
        f = fields.get(key)
        if not f or f["answer"]["state"] == "manual" or f["type"] == "file":
            continue
        value = value.strip()
        if f["options"] and value and any(v not in f["options"] for v in (value.split("\n") if f["type"] == "checkboxes" else [value])):
            raise HTTPException(422, f'Choose one of the listed options for "{f["label"][:80]}".')
        plan["overrides"][key] = value
        f["answer"] = {"state": "ready" if value else "needs_input" if f["required"] else "blank", "value": value, "source": "Your answer" if value else "", "reason": ""}
        if key in body.remember and value:
            save_answer(db, f["label"], value)
    still = sum(f["answer"]["state"] == "needs_input" and f["required"] for f in fields.values())
    only_you = any(f["answer"]["state"] == "manual" and f["required"] for f in fields.values())
    problem = any(s.get("problem") for s in plan["steps"])
    a.plan = plan
    if a.agent_state in ("needs_input", "review"):
        if still:
            a.agent_state, a.agent_message = "needs_input", f"{still} question{'s' if still != 1 else ''} left to answer."
        elif plan["more"] or problem:
            a.agent_state, a.agent_message = "needs_input", "All answered. Prepare again so the agent can open the next page of the form."
        elif only_you:
            a.agent_state, a.agent_message = "needs_you", "The rest must be completed by you. Choose Finish in browser."
        else:
            a.agent_state, a.agent_message, a.status = "review", "All questions answered. Review, then approve to send.", "Awaiting Approval"
    store.log_event(db, a, "answers", f"You edited {len(body.answers)} answer{'s' if len(body.answers) != 1 else ''}")
    db.commit()
    return out(a, db)


class Approve(BaseModel):
    despite_similar: bool = False


@router.post("/{aid}/approve")
def approve(aid: int, body: Approve, db: Session = Depends(get_db)):
    """Your approval. The only route by which a person's application is sent."""
    a = find(db, aid)
    _ready(db, a)
    if why := automation.blocked(a, db):
        raise HTTPException(409, why)
    if not body.despite_similar and (s := discovery.similar_applications(db, a.job)):
        raise HTTPException(409, f"You already applied for {s[0].job.title} at {s[0].job.company}. Tick the box to send this one as well.")
    store.log_event(db, a, "approved", "You approved the answers")
    automation.queue(db, a, "submit", "Approved, waiting to send")
    return out(a, db)


@router.post("/{aid}/handoff")
def handoff(aid: int, db: Session = Depends(get_db)):
    a = find(db, aid)
    _ready(db, a)
    automation.queue(db, a, "handoff", "Opening the form for you")
    return out(a, db)


@router.post("/{aid}/login")
def login(aid: int, db: Session = Depends(get_db)):
    a = find(db, aid)
    if manual_only(a.job.apply_url) or not a.job.apply_url:
        raise HTTPException(409, "The agent does not open this site.")
    agent.enqueue("login", url=a.job.apply_url)
    return {"ok": True}


@router.get("/{aid}/screen/{n}")
def screen(aid: int, n: str, db: Session = Depends(get_db)):
    find(db, aid)
    path = get_config().data_dir / "screens" / f"{aid}-{n}.enc"
    if not (n == "sent" or n.isdigit()) or not path.exists():
        raise HTTPException(404, "No screenshot.")
    return Response(decrypt(path.read_bytes()), media_type="image/jpeg", headers={"Cache-Control": "no-store"})
