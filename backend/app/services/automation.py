"""Automatic preparing and the strict rules for Trusted Auto Apply."""
import time
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import session
from ..forms.agent import agent
from ..models import SUBMITTED, Application, Event, Job, now
from ..net import manual_only, trust_key
from . import discovery, letters, matching, resumes, store


def start_application(db: Session, job: Job, status="Shortlisted") -> Application:
    """Create the application with the best resume version. One per internship."""
    if job.application:
        return job.application
    r = resumes.choose(db, job)
    app = Application(job_id=job.id, status=status, resume_id=r.id if r else None)
    db.add(app)
    db.flush()
    store.log_event(db, app, "created", "Added to your applications" + (f' using "{r.label}"' if r else ''))
    db.commit()
    db.refresh(job)
    return app


def queue(db: Session, app: Application, kind: str, message: str, **kw):
    app.agent_state, app.agent_message = "queued", message
    db.commit()
    agent.enqueue(kind, app.id, **kw)


def blocked(app: Application, db: Session) -> str | None:
    """Reasons the approved plan must not be sent. None means it may go."""
    plan = app.plan or {}
    if app.applied_at or app.status in SUBMITTED:
        return "You have already applied to this internship."
    if app.agent_state != "review" or not plan:
        return "Prepare this application first."
    if plan.get("more") or any(f["answer"]["state"] in ("needs_input", "manual") and f["required"] for s in plan["steps"] for f in s["fields"]):
        return "Some required questions still need an answer."
    if plan["profile_version"] != store.get_profile(db).version:
        return "Your profile changed after this was prepared. Prepare it again so the newest details are used."
    if (plan["resume_id"], plan["letter_id"]) != (app.resume_id, app.letter_id):
        return "The resume or cover letter changed after this was prepared. Prepare it again."
    return None


def trusted_reasons(db: Session, app: Application) -> list[str]:
    """Every rule Trusted Auto Apply would break for this application. Empty means it may be sent without asking."""
    s, job, plan = store.get_setting(db, "automation"), app.job, app.plan or {}
    out = []
    if not s["trusted_enabled"]:
        out.append("Trusted Auto Apply is off")
    if s["paused"]:
        out.append("Automation is paused")
    key = trust_key(job.apply_url)
    if not key or key not in s["trusted_sites"]:
        out.append("This site is not on your trusted list")
    elif not _approved_before(db, key):
        out.append("You have not yet approved and sent an application on this site yourself")
    if not matching.family(job.title) & set(s["trusted_roles"]):
        out.append("This kind of role is not on your trusted list")
    if job.score < max(s["trusted_min_score"], 60):
        out.append("The match is below your limit")
    if (job.match or {}).get("blockers"):
        out.append("There is an eligibility problem")
    if b := blocked(app, db):
        out.append(b)
    if any(f["answer"]["state"] == "review" for st in plan.get("steps", []) for f in st["fields"]):
        out.append("Some answers are drafts or unconfirmed")
    if discovery.similar_applications(db, job):
        out.append("You already applied to a similar role there")
    day = now() - timedelta(hours=24)
    if db.scalar(select(func.count()).select_from(Application).where(Application.submitted_by == "auto", Application.applied_at >= day)) >= min(s["trusted_daily_limit"], 10):
        out.append("The daily limit is reached")
    return out


def _approved_before(db: Session, key: str) -> bool:
    return any(trust_key(a.job.apply_url) == key for a in db.scalars(select(Application).where(Application.submitted_by == "agent", Application.applied_at.is_not(None))))


def auto_prepare():
    """After a scheduled search: prepare the best new matches, then send only those that pass every trusted rule."""
    with session() as db:
        s = store.get_setting(db, "automation")
        if s["paused"] or not s["auto_prepare"]:
            return
        since = now() - timedelta(hours=24)
        done = db.scalar(select(func.count()).select_from(Event).where(Event.kind == "auto_prepare", Event.at >= since))
        room = max(0, min(s["auto_prepare_daily"], 10) - done)
        jobs = [j for j in db.scalars(select(Job).where(~Job.dismissed, Job.score >= s["auto_prepare_min"]).order_by(Job.score.desc()))
                if not j.application and j.apply_url and not manual_only(j.apply_url) and not (j.match or {}).get("blockers") and not discovery.similar_applications(db, j)][:room]
        profile, ids = store.get_profile(db).data, []
        for j in jobs:
            app = start_application(db, j)
            app.letter_id = letters.write(db, j, profile).id
            store.log_event(db, app, "auto_prepare", "Chosen for automatic preparing because of its match")
            queue(db, app, "prepare", "Waiting for the agent")
            ids.append(app.id)
    for app_id in ids:
        for _ in range(400):  # wait for the agent; it works one at a time
            time.sleep(1)
            with session() as db:
                app = db.get(Application, app_id)
                if app.agent_state in ("queued", "working"):
                    continue
                if not trusted_reasons(db, app):
                    store.log_event(db, app, "auto_approved", "Passed every Trusted Auto Apply rule, so it is being sent without asking")
                    queue(db, app, "submit", "Waiting to send", by="auto")
                break
