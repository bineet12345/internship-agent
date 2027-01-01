"""Recurring work. Checks once a minute what is due, so a laptop that was asleep catches up."""
import logging
import threading
from datetime import date, datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select

from ..db import session
from ..models import Application, Event, Job, now
from . import automation, discovery, store

log = logging.getLogger(__name__)
scheduler = BackgroundScheduler(job_defaults={"coalesce": True, "max_instances": 1})
_auto = threading.Lock()


def reminders(today: date | None = None):
    today = today or date.today()
    with session() as db:
        s = store.get_setting(db, "schedule")
        horizon = today + timedelta(days=s["deadline_days"])
        for j in db.scalars(select(Job).where(Job.deadline.between(today, horizon), ~Job.dismissed)):
            a = j.application
            if (a and not a.applied_at and a.status != "Rejected") or (not a and j.score >= s["min_notify_score"]):
                left = (j.deadline - today).days
                when = "today" if left == 0 else "tomorrow" if left == 1 else f"in {left} days"
                store.notify(db, f"deadline:{j.id}:{'last' if left <= 1 else 'soon'}", "deadline", f"Closes {when}: {j.title}, {j.company}", f"Match {j.score}%. Deadline {j.deadline:%d %b %Y}.", f"/find/?id={j.id}")
        for a in db.scalars(select(Application).where(Application.follow_up <= today, Application.status.in_(["Applied", "Assessment", "Interview"]))):
            store.notify(db, f"follow:{a.id}:{a.follow_up}", "follow_up", f"Follow up: {a.job.title}, {a.job.company}", f"Status is {a.status}. You planned to follow up on {a.follow_up:%d %b}.", f"/tracker/?id={a.id}")
        for a in db.scalars(select(Application).where(Application.interview_at.between(now(), now() + timedelta(hours=26)))):
            store.notify(db, f"interview:{a.id}:{a.interview_at}", "interview", f"Interview soon: {a.job.title}, {a.job.company}", "", f"/tracker/?id={a.id}")
        store.prune_notifications(db)


def weekly_summary():
    with session() as db:
        since = now() - timedelta(days=7)
        found = len(list(db.scalars(select(Job.id).where(Job.found_at >= since))))
        sent = list(db.scalars(select(Application).where(Application.applied_at >= since)))
        changes = list(db.scalars(select(Event).where(Event.kind == "status", Event.at >= since)))
        waiting = len(list(db.scalars(select(Application.id).where(Application.status == "Awaiting Approval"))))
        body = "\n".join([f"New internships found: {found}", f"Applications sent: {len(sent)}"] + [f"   {a.job.title}, {a.job.company}" for a in sent[:10]]
                         + [f"Status updates: {len(changes)}", f"Waiting for your approval: {waiting}"])
        store.notify(db, f"weekly:{date.today().isoformat()}", "summary", "Your week in applications", body, "/tracker/")


def search_then_prepare(trigger="schedule"):
    discovery.run(trigger)
    if _auto.acquire(blocking=False):
        try:
            automation.auto_prepare()
        finally:
            _auto.release()


def tick():
    with session() as db:
        s, st = store.get_setting(db, "schedule"), store.get_setting(db, "state")
        paused = store.is_paused(db)
    due = lambda key, hours: not st.get(key) or now() - datetime.fromisoformat(st[key]) >= timedelta(hours=hours)
    marks = {}
    if due("reminders_at", 1):
        reminders()
        marks["reminders_at"] = now().isoformat()
    if s["weekly_summary"]:
        if not st.get("weekly_at"):
            marks["weekly_at"] = now().isoformat()  # first summary comes a week after setup
        elif due("weekly_at", 24 * 7):
            weekly_summary()
            marks["weekly_at"] = now().isoformat()
    last = (st.get("last_search") or {}).get("finished")
    search_due = s["search_every_hours"] and last and now() - datetime.fromisoformat(last) >= timedelta(hours=s["search_every_hours"])
    if marks:
        with session() as db:
            store.set_setting(db, "state", marks)
    if search_due and not paused and not st.get("search_running"):
        threading.Thread(target=search_then_prepare, daemon=True).start()


def start():
    with session() as db:
        store.set_setting(db, "state", {"search_running": False})
    scheduler.add_job(tick, "interval", minutes=1, id="tick", next_run_time=datetime.now() + timedelta(seconds=5))
    scheduler.start()
