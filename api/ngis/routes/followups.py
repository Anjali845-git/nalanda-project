"""Phase 3: drafting mail to the officer, and tracking whether a reply came."""
from __future__ import annotations

import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import drafts, features, mail
from .. import models as m
from ..database import apply_tenant_scope
from ..deps import Principal, audit, current_principal, emit, ensure_visible, get_db, require_role
from .letters import _get_visible, letter_out

log = logging.getLogger("ngis")
router = APIRouter(prefix="/api", tags=["followups"])


def _out(f: m.Followup) -> dict:
    return {"id": f.id, "sent_at": f.sent_at, "expect_by": f.expect_by,
            "replied_at": f.replied_at, "note": f.note,
            "late": f.replied_at is None and f.expect_by < m.ist_date()}


def _open_letter(db: Session, p: Principal, letter_id: int) -> m.Letter:
    l = _get_visible(db, p, letter_id)
    if l.state != "ready" or l.erased_at:
        raise HTTPException(409, "यह पत्र अभी तैयार नहीं है · This letter isn't ready")
    return l


class DraftIn(BaseModel):
    kind: str = Field("first", pattern="^(first|reminder)$")
    lang: str = Field("hi", pattern="^(hi|en)$")


@router.post("/letters/{letter_id}/draft-email")
def draft_email(letter_id: int, body: DraftIn, p: Principal = Depends(current_principal),
                db: Session = Depends(get_db, scope="function")):
    l = _open_letter(db, p, letter_id)
    if not features.enabled(db, l.unit_id, "followups"):
        raise HTTPException(403, "यह सुविधा बंद है · This is switched off")
    subject = (f"Reminder: grievance {l.case_no}" if body.kind == "reminder" else f"Grievance {l.case_no}") \
        if body.lang == "en" else \
        (f"स्मरण पत्र: शिकायत {l.case_no}" if body.kind == "reminder" else f"शिकायत {l.case_no}")
    fallback = drafts.template(l, body.kind, body.lang)
    if body.kind == "reminder" and body.lang == "hi":   # one may be waiting already
        ready = db.scalar(select(m.Reminder).join(m.Followup, m.Followup.id == m.Reminder.followup_id).where(
            m.Reminder.letter_id == l.id, m.Followup.replied_at.is_(None), m.Reminder.for_sent_at == m.Followup.sent_at))
        if ready:
            return {"subject": ready.subject, "body": ready.body, "ai": ready.ai}
    fields = drafts.fields_for(db, l)
    db.commit()   # don't hold a database connection while waiting for the AI
    text = drafts.draft(fields, body.kind, body.lang)
    apply_tenant_scope(db, p.unit_ids)
    return {"subject": subject, "body": text or fallback, "ai": text is not None}


class SentIn(BaseModel):
    officer_id: int | None = None
    days: int = Field(7, ge=1, le=90)
    body: str | None = Field(None, max_length=10000)


@router.post("/letters/{letter_id}/followups", status_code=201)
def mark_sent(letter_id: int, body: SentIn, p: Principal = Depends(current_principal),
              db: Session = Depends(get_db, scope="function")):
    l = _open_letter(db, p, letter_id)
    return _record_sent(db, p, l, body)


def _record_sent(db: Session, p: Principal, l: m.Letter, body: SentIn) -> dict:
    if l.status == "Resolved":
        raise HTTPException(409, "यह मामला निपट चुका है · This case is already resolved")
    if body.officer_id:
        o = db.get(m.Officer, body.officer_id)
        if not o or o.unit_id != l.unit_id:
            raise HTTPException(404, "Not found")
    # One wait per case: sending a reminder restarts it instead of adding another.
    f = db.scalar(select(m.Followup).where(m.Followup.letter_id == l.id, m.Followup.replied_at.is_(None)))
    if not f:
        f = m.Followup(unit_id=l.unit_id, letter_id=l.id)
        db.add(f)
    f.officer_id, f.user_id, f.sent_at = body.officer_id, p.user.id, m.utcnow()
    f.expect_by = m.ist_date() + timedelta(days=body.days)
    if l.status == "Open":
        db.add(m.Correction(unit_id=l.unit_id, letter_id=l.id, user_id=p.user.id,
                            field="status", old_value="Open", new_value="In Progress"))
        l.status = "In Progress"
    if body.body and body.body.strip():
        drafts.remember(db, l, body.body)
    db.flush()
    audit(db, "followup.sent", unit_id=l.unit_id, user_id=p.user.id, target=l.case_no)
    emit(db, l.unit_id, "letter.updated", l.id)
    return _out(f)


class SendIn(BaseModel):
    officer_id: int
    subject: str = Field(min_length=2, max_length=200, pattern=r"^[^\r\n]+$")
    body: str = Field(min_length=2, max_length=10000)


@router.post("/letters/{letter_id}/send-email", status_code=201)
def send_email(letter_id: int, body: SendIn, p: Principal = Depends(require_role("admin", "sdo")),
               db: Session = Depends(get_db, scope="function")):
    """Sends from the office mailbox. SDO only: this leaves the building."""
    l = _open_letter(db, p, letter_id)
    if not mail.configured():
        raise HTTPException(503, "दफ़्तर का ईमेल अभी नहीं जुड़ा · The office mailbox isn't connected")
    if not features.enabled(db, l.unit_id, "followups"):
        raise HTTPException(403, "यह सुविधा बंद है · This is switched off")
    if l.status == "Resolved":
        raise HTTPException(409, "यह मामला निपट चुका है · This case is already resolved")
    o = db.get(m.Officer, body.officer_id)
    if not o or o.unit_id != l.unit_id or not o.active:
        raise HTTPException(404, "Not found")
    if not o.email:
        raise HTTPException(422, "इस अधिकारी का ईमेल नहीं है · This officer has no email address")
    to = o.email
    db.commit()   # don't hold a database connection while talking to the mail server
    try:
        mail.send(to, body.subject, body.body)
    except Exception as e:  # noqa: BLE001 — type only: messages may quote the mail
        log.error("sending mail failed: %s", type(e).__name__)
        raise HTTPException(502, "ईमेल नहीं जा पाया · The email could not be sent")
    apply_tenant_scope(db, p.unit_ids)
    db.refresh(l)
    audit(db, "email.sent", unit_id=l.unit_id, user_id=p.user.id, target=l.case_no)
    return _record_sent(db, p, l, SentIn(officer_id=body.officer_id, body=body.body))


@router.get("/letters/{letter_id}/followups")
def for_letter(letter_id: int, p: Principal = Depends(current_principal),
               db: Session = Depends(get_db, scope="function")):
    l = _get_visible(db, p, letter_id)
    return [_out(f) for f in db.scalars(select(m.Followup).where(m.Followup.letter_id == l.id)
                                        .order_by(m.Followup.id.desc()).limit(30))]


class ReplyIn(BaseModel):
    note: str | None = Field(None, max_length=2000)


@router.post("/followups/{followup_id}/reply")
def mark_replied(followup_id: int, body: ReplyIn, p: Principal = Depends(current_principal),
                 db: Session = Depends(get_db, scope="function")):
    f = db.get(m.Followup, followup_id)
    if not f:
        raise HTTPException(404, "Not found")
    ensure_visible(p, f.unit_id)
    l = _open_letter(db, p, f.letter_id)
    if f.replied_at:
        raise HTTPException(409, "जवाब पहले ही दर्ज है · The reply is already recorded")
    f.replied_at, f.note = m.utcnow(), (body.note or "").strip() or None
    audit(db, "followup.replied", unit_id=f.unit_id, user_id=p.user.id, target=l.case_no)
    emit(db, f.unit_id, "letter.updated", l.id)
    return _out(f)


@router.get("/followups/late")
def late(p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    """Open cases where the officer's reply is overdue, longest wait first."""
    rows = db.execute(select(m.Followup, m.Letter).join(m.Letter, m.Letter.id == m.Followup.letter_id).where(
        m.Followup.unit_id.in_(p.unit_ids), m.Followup.replied_at.is_(None),
        m.Followup.expect_by < m.ist_date(), m.Letter.status != "Resolved", m.Letter.erased_at.is_(None))
        .order_by(m.Followup.expect_by).limit(50)).all()
    on: dict[int, bool] = {}
    out = []
    for f, l in rows:
        if l.unit_id not in on:
            on[l.unit_id] = features.enabled(db, l.unit_id, "followups")
        if on[l.unit_id]:
            out.append({**letter_out(l), "expect_by": f.expect_by})
    return out
