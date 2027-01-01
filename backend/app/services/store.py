"""Settings, notifications and the master profile: small helpers shared by everything else."""
import logging
import smtplib
from datetime import timedelta
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_config
from ..models import Event, Notification, Profile, Setting, now
from .profile_schema import empty

log = logging.getLogger(__name__)

DEFAULTS: dict = {
    "search": {
        "roles": ["AI/ML Intern", "Machine Learning Intern", "Generative AI Intern", "Data Science Intern", "Software Development Engineer Intern",
                  "Software Engineering Intern", "Backend Developer Intern", "Full Stack Developer Intern", "Frontend Developer Intern"],
        "locations": ["India", "Remote"], "internships_only": True, "max_age_days": 60,
        "himalayas": True, "arbeitnow": False, "adzuna": True, "boards": None,
    },
    "schedule": {"search_every_hours": 24, "weekly_summary": True, "deadline_days": 3, "follow_up_days": 7, "min_notify_score": 70,
                 "notify_matches": True, "email": False},
    "automation": {"paused": False, "show_browser": True, "auto_prepare": False, "auto_prepare_min": 70, "auto_prepare_daily": 3,
                   "trusted_enabled": False, "trusted_sites": [], "trusted_roles": [], "trusted_min_score": 80, "trusted_daily_limit": 2},
    "state": {},
}


def get_setting(db: Session, key: str) -> dict:
    row = db.get(Setting, key)
    return {**DEFAULTS[key], **(row.value if row else {})}


def set_setting(db: Session, key: str, changes: dict) -> dict:
    value = {**get_setting(db, key), **{k: v for k, v in changes.items() if k in DEFAULTS[key] or key == "state"}}
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))
    db.commit()
    return value


def is_paused(db: Session) -> bool:
    return get_setting(db, "automation")["paused"]


def get_profile(db: Session) -> Profile:
    p = db.get(Profile, 1)
    if not p:
        p = Profile(id=1, data=empty(), verified=[])
        db.add(p)
        db.commit()
    p_data = {**empty(), **p.data}
    if p_data != p.data:
        p.data = p_data
    return p


def log_event(db: Session, app, kind: str, message: str):
    db.add(Event(application_id=app.id, kind=kind, message=message))
    app.updated_at = now()


def notify(db: Session, key: str, kind: str, title: str, body: str = "", link: str = "") -> bool:
    """Create a notification once per key. Returns False when it already existed."""
    if db.scalar(select(Notification.id).where(Notification.key == key)):
        return False
    db.add(Notification(key=key, kind=kind, title=title, body=body, link=link))
    db.commit()
    if get_setting(db, "schedule")["email"]:
        try:
            send_email(title, body)
        except Exception as e:  # email is a convenience; the in-app notification already exists
            log.warning("Email not sent: %s", type(e).__name__)
    return True


def email_ready() -> bool:
    c = get_config()
    return bool(c.smtp_host and c.notify_email)


def send_email(subject: str, body: str):
    c = get_config()
    if not email_ready():
        return
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = subject.replace("\n", " "), c.smtp_user or c.notify_email, c.notify_email
    m.set_content(body or subject)
    with smtplib.SMTP(c.smtp_host, c.smtp_port, timeout=20) as s:
        s.starttls()
        if c.smtp_user:
            s.login(c.smtp_user, c.smtp_password)
        s.send_message(m)


def prune_notifications(db: Session):
    for n in db.scalars(select(Notification).where(Notification.read, Notification.created_at < now() - timedelta(days=120))):
        db.delete(n)
    db.commit()
