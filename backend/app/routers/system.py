from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import get_config
from ..db import get_db
from ..forms.agent import agent
from ..models import STATUSES, Application, Event, Job, Notification, Resume, now
from ..net import NEVER_TRUST, SHARED_HOSTS, trust_key
from ..services import discovery, llm, store
from ..sources import feeds
from ..sources.boards import DEFAULT_BOARDS

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    apps = list(db.scalars(select(Application)))
    by = {s: sum(a.status == s for a in apps) for s in STATUSES}
    sent = [a for a in apps if a.applied_at]
    reached = lambda s: {a.id for a in apps if a.status == s} | set(db.scalars(select(Event.application_id).where(Event.kind == "status", Event.message.like(f"% to {s}"))))
    brief = lambda j: {"id": j.id, "title": j.title, "company": j.company, "location": j.location, "score": j.score, "deadline": j.deadline, "recommendation": j.recommendation, "required": (j.match or {}).get("required", [])}
    top = [j for j in db.scalars(select(Job).where(~Job.dismissed).order_by(Job.score.desc()).limit(80)) if not j.application and not (j.deadline and j.deadline < now().date())][:5]
    attention = [{"id": a.id, "title": a.job.title, "company": a.job.company, "state": a.agent_state, "message": a.agent_message} for a in apps if a.agent_state in ("review", "needs_input", "needs_you", "unconfirmed", "handoff") and not a.applied_at]
    soon = [brief(j) | {"application_id": j.application.id if j.application else None} for j in db.scalars(select(Job).where(Job.deadline.between(now().date(), now().date() + timedelta(days=10)), ~Job.dismissed).order_by(Job.deadline))
            if (j.application and not j.application.applied_at) or (not j.application and j.score >= 60)][:5]
    follow = [{"id": a.id, "title": a.job.title, "company": a.job.company, "date": a.follow_up} for a in sorted((a for a in sent if a.follow_up), key=lambda a: a.follow_up)][:5]
    missing: dict[str, int] = {}
    for j in db.scalars(select(Job).where(~Job.dismissed, Job.score >= 40)):
        for s in (j.match or {}).get("missing", []):
            missing[s] = missing.get(s, 0) + 1
    p = store.get_profile(db)
    return {"counts": {"found": db.scalar(select(func.count()).select_from(Job)), "prepared": sum(bool(a.plan) for a in apps), "submitted": len(sent), "pending": by["Awaiting Approval"], "shortlisted": by["Shortlisted"],
                       "interviews": len(reached("Interview")), "rejected": by["Rejected"], "offers": by["Selected"]}, "by_status": by, "top": [brief(j) for j in top], "attention": attention, "closing": soon, "follow_ups": follow,
            "gaps": [{"skill": s, "jobs": n} for s, n in sorted(missing.items(), key=lambda x: -x[1])[:6]],
            "setup": {"resume": db.scalar(select(Resume.id)) is not None, "confirmed": bool(p.data.get("full_name")) and not [k for k in p.data if p.data[k] and k not in p.verified], "searched": bool(store.get_setting(db, "state").get("last_search")), "ai": llm.available()},
            "name": (p.data.get("full_name") or "").split(" ")[0]}


@router.get("/status")
def status(db: Session = Depends(get_db)):
    """Small and cheap: the page asks for this every few seconds."""
    a = store.get_setting(db, "automation")
    return {"paused": a["paused"], "trusted": a["trusted_enabled"], "working_on": agent.current, "waiting": agent.q.qsize(), "searching": bool(store.get_setting(db, "state").get("search_running")),
            "unread": db.scalar(select(func.count()).select_from(Notification).where(~Notification.read)), "approvals": db.scalar(select(func.count()).select_from(Application).where(Application.agent_state == "review", Application.applied_at.is_(None)))}


class Pause(BaseModel):
    paused: bool


@router.post("/pause")
def pause(body: Pause, db: Session = Depends(get_db)):
    store.set_setting(db, "automation", {"paused": body.paused})
    if body.paused:
        agent.stop_now()
    return {"paused": body.paused}


@router.get("/notifications")
def notifications(db: Session = Depends(get_db)):
    return [{"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "link": n.link, "read": n.read, "created_at": n.created_at} for n in db.scalars(select(Notification).order_by(Notification.id.desc()).limit(60))]


@router.post("/notifications/read")
def mark_read(db: Session = Depends(get_db)):
    db.execute(update(Notification).values(read=True))
    db.commit()
    return {"ok": True}


@router.get("/settings")
def settings(db: Session = Depends(get_db)):
    c = get_config()
    search = store.get_setting(db, "search")
    search["boards"] = search["boards"] if search["boards"] is not None else DEFAULT_BOARDS
    return {"search": search, "schedule": store.get_setting(db, "schedule"), "automation": store.get_setting(db, "automation"),
            "connections": {"ai": llm.describe(), "adzuna": bool(c.adzuna_app_id and c.adzuna_app_key), "email": store.email_ready(), "browser": c.browser_channel or "chromium"}}


class Settings(BaseModel):
    search: dict | None = None
    schedule: dict | None = None
    automation: dict | None = None


LIMITS = {"search_every_hours": (0, 336), "deadline_days": (1, 30), "follow_up_days": (1, 60), "min_notify_score": (0, 100), "max_age_days": (7, 365), "auto_prepare_min": (50, 100), "auto_prepare_daily": (1, 10),
          "trusted_min_score": (60, 100), "trusted_daily_limit": (1, 10)}


@router.put("/settings")
def save(body: Settings, db: Session = Depends(get_db)):
    for key, changes in body.model_dump(exclude_none=True).items():
        for k, v in list(changes.items()):
            if k not in store.DEFAULTS[key]:
                changes.pop(k)
                continue
            default = store.DEFAULTS[key][k]
            if k in LIMITS:
                if not isinstance(v, int) or not LIMITS[k][0] <= v <= LIMITS[k][1]:
                    raise HTTPException(422, f"Choose a number from {LIMITS[k][0]} to {LIMITS[k][1]}.")
            elif isinstance(default, bool) and not isinstance(v, bool) or isinstance(default, list) and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
                raise HTTPException(422, "That setting has the wrong form.")
        if key == "automation" and "trusted_sites" in changes:
            sites = []
            for s in filter(None, (x.strip() for x in changes["trusted_sites"])):
                t = trust_key(s if "://" in s else "https://" + s)
                if not t:
                    why = "anyone can publish a form there, so each one needs your approval" if any(h in s for h in NEVER_TRUST) else "add the employer's part of the address too" if any(h in s for h in SHARED_HOSTS) else "it does not allow automated applying"
                    raise HTTPException(422, f"{s} cannot be trusted for auto-submit: {why}.")
                sites.append(t)
            changes["trusted_sites"] = sorted(set(sites))
        if key == "search" and isinstance(changes.get("boards"), list):
            lines = [x.strip() for x in changes["boards"] if x.strip()]
            if bad := [x for x in lines if not feeds.parse_board(x)]:
                raise HTTPException(422, f'"{bad[0][:80]}" is not a Greenhouse, Lever or Ashby careers page.')
            changes["boards"] = ["{}:{}|{}".format(*feeds.parse_board(x)) for x in lines]
        store.set_setting(db, key, changes)
    if body.search:
        discovery.rescore(db)
    return settings(db)


class Ping(BaseModel):
    ok: bool


@router.post("/settings/test-ai")
def test_ai():
    try:
        llm.ask("Reply with ok set to true.", "Connection test.", Ping, 400)
    except llm.LLMError as e:
        raise HTTPException(503, str(e)) from e
    return {"ok": True, **llm.describe()}


@router.post("/settings/test-email")
def test_email():
    if not store.email_ready():
        raise HTTPException(422, "Add SMTP_HOST and NOTIFY_EMAIL to backend/.env first, then restart.")
    try:
        store.send_email("Test from your internship agent", "Email notifications are working.")
    except Exception as e:
        raise HTTPException(503, f"The email was not sent ({type(e).__name__}). Check the SMTP settings in backend/.env.") from e
    return {"ok": True}
