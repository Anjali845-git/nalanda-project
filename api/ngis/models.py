"""Data model.

The office tree mirrors the real government hierarchy so the product can grow
from one SDO office to all of Bihar (and to other office types) without a
schema change:

    state → division → district → subdivision (SDO office) → users

Phase 1 switches on subdivisions only; a district admin sees every office
below it.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import (JSON, Boolean, CheckConstraint, Date, DateTime, Float,
                        ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

UNIT_KINDS = ("state", "division", "district", "subdivision")
ROLES = ("admin", "sdo", "clerk")
LETTER_STATES = ("queued", "reading", "ready", "needs_text", "failed")
CASE_STATUSES = ("Open", "In Progress", "Resolved")
PRIORITIES = ("High", "Medium", "Low")
JOB_STATES = ("queued", "running", "done", "failed")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


IST = timedelta(hours=5, minutes=30)  # India has no DST, so a fixed offset is exact


def ist_date(ts: datetime | None = None) -> date:
    """The calendar date in India, whatever timezone the server runs in."""
    return ((ts or utcnow()) + IST).date()


def _in(col: str, values) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class Unit(Base):
    __tablename__ = "units"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(120))
    name_hi: Mapped[str | None] = mapped_column(String(120))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("units.id"), index=True)
    # Short code used in case numbers, e.g. HLS → HLS-2026-000123
    code: Mapped[str] = mapped_column(String(8), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (CheckConstraint(_in("kind", UNIT_KINDS), name="ck_unit_kind"),)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    role: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(120))
    username: Mapped[str] = mapped_column(String(64), unique=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    unit: Mapped[Unit] = relationship()
    __table_args__ = (CheckConstraint(_in("role", ROLES), name="ck_user_role"),)


class Pairing(Base):
    """One-time code behind the 'scan to add letters' QR. Only its hash is
    stored; it dies after first use or `pairing_minutes`."""
    __tablename__ = "pairings"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)


class Device(Base):
    """A clerk's phone, linked once by QR. Its token can ONLY upload letters
    to its own office — it cannot read anything."""
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    label: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    user: Mapped[User] = relationship()


class Letter(Base):
    __tablename__ = "letters"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    case_no: Mapped[str | None] = mapped_column(String(24), unique=True)
    # Generated on the phone. Makes offline re-sends idempotent: the same
    # photo synced twice is stored once.
    client_uuid: Mapped[str] = mapped_column(String(36), default=lambda: str(uuid.uuid4()))
    state: Mapped[str] = mapped_column(String(12), default="queued")
    source: Mapped[str] = mapped_column(String(12), default="phone")  # phone|desktop|typed
    image_key: Mapped[str | None] = mapped_column(String(200))
    captured_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    # ---- what the AI read (PII: erased by the retention job) ----
    transcription: Mapped[str | None] = mapped_column(Text)
    complainant_name: Mapped[str | None] = mapped_column(String(160))
    complainant_phone: Mapped[str | None] = mapped_column(String(20))
    village: Mapped[str | None] = mapped_column(String(120))
    summary_en: Mapped[str | None] = mapped_column(Text)
    letter_date: Mapped[str | None] = mapped_column(String(40))
    ocr_confidence: Mapped[float | None] = mapped_column(Float)

    # ---- sorting (kept after erasure, for statistics) ----
    block: Mapped[str | None] = mapped_column(String(80))
    category: Mapped[str | None] = mapped_column(String(80))
    department: Mapped[str | None] = mapped_column(String(160))
    priority: Mapped[str] = mapped_column(String(8), default="Medium")
    sort_confidence: Mapped[float | None] = mapped_column(Float)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)

    # ---- case handling ----
    status: Mapped[str] = mapped_column(String(12), default="Open")
    due_on: Mapped[date | None] = mapped_column(Date, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    erased_at: Mapped[datetime | None] = mapped_column(DateTime)
    error: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("unit_id", "client_uuid", name="uq_letter_client_uuid"),
        CheckConstraint(_in("state", LETTER_STATES), name="ck_letter_state"),
        CheckConstraint(_in("status", CASE_STATUSES), name="ck_letter_status"),
        CheckConstraint(_in("priority", PRIORITIES), name="ck_letter_priority"),
        Index("ix_letters_unit_status_due", "unit_id", "status", "due_on"),
    )


class Correction(Base):
    """Every fix a clerk makes to what the AI decided. This is the training
    signal: Phase 2 feeds it back as examples and measures accuracy from it."""
    __tablename__ = "corrections"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    letter_id: Mapped[int] = mapped_column(ForeignKey("letters.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    field: Mapped[str] = mapped_column(String(40))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Job(Base):
    """Background work queue in the database itself: no Redis to run. On
    Postgres workers claim jobs with FOR UPDATE SKIP LOCKED, so any number of
    worker processes can run side by side."""
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(24))
    letter_id: Mapped[int | None] = mapped_column(ForeignKey("letters.id"), index=True)
    state: Mapped[str] = mapped_column(String(10), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    run_after: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    locked_by: Mapped[str | None] = mapped_column(String(64))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (
        CheckConstraint(_in("state", JOB_STATES), name="ck_job_state"),
        Index("ix_jobs_claim", "state", "run_after"),
    )


class Event(Base):
    """Feed for live updates. Desktops stream new rows over SSE. Stored in the
    DB (not in process memory) so it works with many API servers."""
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    letter_id: Mapped[int | None] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AuditLog(Base):
    """Append-only: who did what, when. Never stores letter contents."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int | None] = mapped_column(ForeignKey("units.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer)
    device_id: Mapped[int | None] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(48))
    target: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict | None] = mapped_column(JSON)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


# ------------------------------------------------------------------ Phase 2
class Officer(Base):
    """Who to contact for each kind of case, per SDO office."""
    __tablename__ = "officers"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    category: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(120))
    designation: Mapped[str] = mapped_column(String(160))
    phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(160))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Contact(Base):
    """A call / letter / email / WhatsApp *started* from a case. The browser
    can't tell us whether the call was answered or the message sent."""
    __tablename__ = "contacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    letter_id: Mapped[int] = mapped_column(ForeignKey("letters.id"), index=True)
    officer_id: Mapped[int | None] = mapped_column(ForeignKey("officers.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(10))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class IssueLink(Base):
    """'This letter is about the same problem as that one' — always confirmed
    by a person. root_id is the first letter of the group."""
    __tablename__ = "issue_links"
    letter_id: Mapped[int] = mapped_column(ForeignKey("letters.id"), primary_key=True)
    root_id: Mapped[int] = mapped_column(ForeignKey("letters.id"), index=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    linked_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class FeatureFlag(Base):
    """Only overrides are stored; defaults live in features.py."""
    __tablename__ = "feature_flags"
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), primary_key=True)
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean)


class Translation(Base):
    """One AI translation per letter and language. `source_hash` ties it to
    the exact text translated: fix the letter and the old one stops showing."""
    __tablename__ = "translations"
    letter_id: Mapped[int] = mapped_column(ForeignKey("letters.id"), primary_key=True)
    lang: Mapped[str] = mapped_column(String(2), primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    source_hash: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    complete: Mapped[bool] = mapped_column(Boolean, default=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Photo(Base):
    """Letter photos, when NGIS_MEDIA_STORE=db."""
    __tablename__ = "photos"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)


# ------------------------------------------------------------------ Phase 3
class Followup(Base):
    """'We wrote to the officer and are waiting for an answer.' Marked by a
    person: NGIS doesn't read anyone's mailbox."""
    __tablename__ = "followups"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    letter_id: Mapped[int] = mapped_column(ForeignKey("letters.id"), index=True)
    officer_id: Mapped[int | None] = mapped_column(ForeignKey("officers.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expect_by: Mapped[date] = mapped_column(Date)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime)
    note: Mapped[str | None] = mapped_column(Text)


class AiUsage(Base):
    """Paid AI calls per office, per day in India, per kind."""
    __tablename__ = "ai_usage"
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    calls: Mapped[int] = mapped_column(Integer, default=0)


class RuleDoc(Base):
    """A circular or rule book an office has added, for search and Q&A."""
    __tablename__ = "rule_docs"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(200))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RuleChunk(Base):
    __tablename__ = "rule_chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("rule_docs.id"), index=True)
    page: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)


class CustomCategory(Base):
    """A department an office added for itself. Anyone may suggest; an SDO approves."""
    __tablename__ = "custom_categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    suggested_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("unit_id", "name", name="uq_custom_category"),)


class DeadlineRule(Base):
    """An office's own target days for a category. Absent = the built-in default."""
    __tablename__ = "deadline_rules"
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), primary_key=True)
    category: Mapped[str] = mapped_column(String(80), primary_key=True)
    days: Mapped[int] = mapped_column(Integer)


class Escalation(Base):
    """A case an SDO has raised to the district."""
    __tablename__ = "escalations"
    letter_id: Mapped[int] = mapped_column(ForeignKey("letters.id"), primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)


class Consent(Base):
    """Whether the citizen's consent to hold their details was recorded or withdrawn."""
    __tablename__ = "consents"
    letter_id: Mapped[int] = mapped_column(ForeignKey("letters.id"), primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(10))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Licence(Base):
    __tablename__ = "licences"
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), primary_key=True)
    valid_until: Mapped[date] = mapped_column(Date)
    yearly_fee: Mapped[int] = mapped_column(Integer)


class DraftExample(Base):
    """An email as a person actually sent it (masked). Future drafts copy its tone."""
    __tablename__ = "draft_examples"
    letter_id: Mapped[int] = mapped_column(ForeignKey("letters.id"), primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    category: Mapped[str | None] = mapped_column(String(80))
    text: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Reminder(Base):
    """A reminder prepared ahead of time, waiting for a person to approve it.
    `for_sent_at` ties it to one wait: write again and it no longer applies."""
    __tablename__ = "reminders"
    followup_id: Mapped[int] = mapped_column(ForeignKey("followups.id"), primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    letter_id: Mapped[int] = mapped_column(ForeignKey("letters.id"), index=True)
    for_sent_at: Mapped[datetime] = mapped_column(DateTime)
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    ai: Mapped[bool] = mapped_column(Boolean, default=False)


class LetterVector(Base):
    """A letter's embedding, for search by meaning. Derived from personal text,
    so it is erased with the letter."""
    __tablename__ = "letter_vectors"
    letter_id: Mapped[int] = mapped_column(ForeignKey("letters.id"), primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"), index=True)
    model: Mapped[str] = mapped_column(String(80))
    source_hash: Mapped[str] = mapped_column(String(64))
    vector: Mapped[list] = mapped_column(JSON)
