from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .crypto import EncryptedJSON
from .db import Base


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)  # stored as naive UTC


STATUSES = ["Discovered", "Shortlisted", "Ready to Apply", "Awaiting Approval", "Applied",
            "Assessment", "Interview", "Selected", "Rejected"]
SUBMITTED = {"Applied", "Assessment", "Interview", "Selected", "Rejected"}


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(255))


class LoginSession(Base):
    __tablename__ = "login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class Profile(Base):
    """The one master profile. `data` holds every field; `verified` lists fields the user has confirmed."""
    __tablename__ = "profile"
    id: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[dict] = mapped_column(EncryptedJSON, default=dict)
    verified: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Resume(Base):
    __tablename__ = "resumes"
    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(200))
    filename: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(100))
    stored_as: Mapped[str] = mapped_column(String(100))  # encrypted file in data/resumes
    text: Mapped[str] = mapped_column(EncryptedJSON, default="")
    parsed: Mapped[dict] = mapped_column(EncryptedJSON, default=dict)
    roles: Mapped[list] = mapped_column(JSON, default=list)  # role families this version suits
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    parsed_by: Mapped[str] = mapped_column(String(20), default="rules")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class SavedAnswer(Base):
    """Answers the user gave once and wants reused on later forms."""
    __tablename__ = "saved_answers"
    id: Mapped[int] = mapped_column(primary_key=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(EncryptedJSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    company: Mapped[str] = mapped_column(String(200))
    location: Mapped[str] = mapped_column(String(300), default="")
    work_mode: Mapped[str] = mapped_column(String(20), default="")  # Remote / Hybrid / On-site / ""
    paid: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    stipend: Mapped[str] = mapped_column(String(120), default="")
    duration: Mapped[str] = mapped_column(String(80), default="")
    duration_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text, default="")
    apply_url: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(80), default="")
    posted_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    analysis: Mapped[dict] = mapped_column(JSON, default=dict)
    match: Mapped[dict] = mapped_column(JSON, default=dict)
    score: Mapped[int] = mapped_column(Integer, default=0)
    recommendation: Mapped[str] = mapped_column(String(30), default="")
    dismissed: Mapped[bool] = mapped_column(Boolean, default=False)
    found_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    application: Mapped["Application | None"] = relationship(back_populates="job", uselist=False)


class Letter(Base):
    __tablename__ = "letters"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"))
    body: Mapped[str] = mapped_column(EncryptedJSON)
    written_by: Mapped[str] = mapped_column(String(20), default="template")  # template / ai / edited
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    job: Mapped[Job] = relationship()


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("job_id"),)  # one application per internship, enforced by the database
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"))
    status: Mapped[str] = mapped_column(String(30), default="Shortlisted")
    resume_id: Mapped[int | None] = mapped_column(ForeignKey("resumes.id"), nullable=True)
    letter_id: Mapped[int | None] = mapped_column(ForeignKey("letters.id"), nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    follow_up: Mapped[date | None] = mapped_column(Date, nullable=True)
    interview_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    submitted_by: Mapped[str] = mapped_column(String(20), default="")  # agent / auto / me
    # Form agent state: idle, queued, working, needs_input, review, handoff, submitted, failed, stopped
    agent_state: Mapped[str] = mapped_column(String(20), default="idle")
    agent_message: Mapped[str] = mapped_column(Text, default="")
    plan: Mapped[dict | None] = mapped_column(EncryptedJSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    job: Mapped[Job] = relationship(back_populates="application")
    resume: Mapped[Resume | None] = relationship()
    letter: Mapped[Letter | None] = relationship()
    events: Mapped[list["Event"]] = relationship(order_by="Event.id", cascade="all, delete-orphan")


class Event(Base):
    """Permanent log of everything that happened to an application."""
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"))
    at: Mapped[datetime] = mapped_column(DateTime, default=now)
    kind: Mapped[str] = mapped_column(String(30))
    message: Mapped[str] = mapped_column(Text)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200), unique=True)  # prevents repeating the same reminder
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(300), default="")
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
