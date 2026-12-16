"""What an office decides for itself: its departments and deadlines, what to
escalate, consent, and its licence."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..deps import Principal, audit, current_principal, emit, ensure_visible, get_db, require_role
from ..letters import erase_personal_data
from ..sorting import CATEGORIES, category_info, days_for
from .letters import _get_visible, letter_out

router = APIRouter(prefix="/api", tags=["office"])
senior = require_role("admin", "sdo")


# ------------------------------------------------- suggested departments
class SuggestIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    letter_id: int


@router.post("/category-suggestions", status_code=201)
def suggest(body: SuggestIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    l = _get_visible(db, p, body.letter_id)
    name = " ".join(body.name.split())
    if len(name) < 2:
        raise HTTPException(422, "नाम लिखें · Write a name")
    if name in CATEGORIES or db.scalar(select(m.CustomCategory.id).where(
            m.CustomCategory.unit_id == l.unit_id, m.CustomCategory.name == name)):
        raise HTTPException(409, "यह विभाग पहले से है या सुझाया जा चुका है · Already there or already suggested")
    c = m.CustomCategory(unit_id=l.unit_id, name=name, suggested_by=p.user.id)
    db.add(c)
    db.flush()
    audit(db, "category.suggested", unit_id=l.unit_id, user_id=p.user.id, target=str(c.id))
    return {"id": c.id, "name": name}


@router.get("/category-suggestions")
def suggestions(p: Principal = Depends(senior), db: Session = Depends(get_db, scope="function")):
    return [{"id": c.id, "name": c.name} for c in db.scalars(select(m.CustomCategory).where(
        m.CustomCategory.unit_id.in_(p.unit_ids), m.CustomCategory.approved.is_(False)).order_by(m.CustomCategory.id))]


class DecideIn(BaseModel):
    approve: bool


@router.post("/category-suggestions/{cid}")
def decide(cid: int, body: DecideIn, p: Principal = Depends(senior), db: Session = Depends(get_db, scope="function")):
    c = db.get(m.CustomCategory, cid)
    if not c or c.approved:
        raise HTTPException(404, "Not found")
    ensure_visible(p, c.unit_id)
    if body.approve:
        c.approved = True
    else:
        db.delete(c)
    audit(db, "category.approved" if body.approve else "category.declined", unit_id=c.unit_id, user_id=p.user.id, target=str(cid))
    return {"ok": True}


# ------------------------------------------------- deadlines
class DeadlineIn(BaseModel):
    category: str
    days: int = Field(ge=1, le=365)


@router.post("/deadlines")
def set_deadline(body: DeadlineIn, p: Principal = Depends(require_role("sdo")), db: Session = Depends(get_db, scope="function")):
    unit_id = p.user.unit_id
    if body.category not in CATEGORIES and not db.scalar(select(m.CustomCategory.id).where(
            m.CustomCategory.unit_id == unit_id, m.CustomCategory.name == body.category, m.CustomCategory.approved.is_(True))):
        raise HTTPException(422, "Unknown category")
    db.merge(m.DeadlineRule(unit_id=unit_id, category=body.category, days=body.days))
    audit(db, "deadline.changed", unit_id=unit_id, user_id=p.user.id, detail={"category": body.category, "days": body.days})
    db.flush()
    return {"category": body.category, "days": days_for(db, unit_id, body.category)}


# ------------------------------------------------- departments at a glance
@router.get("/departments")
def departments(p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    late = func.sum(case((m.Letter.due_on < m.ist_date(), 1), else_=0))
    rows = db.execute(select(m.Letter.category, func.count(), late).where(
        m.Letter.unit_id.in_(p.unit_ids), m.Letter.state == "ready", m.Letter.status != "Resolved")
        .group_by(m.Letter.category)).all()
    officers: dict[str, m.Officer] = {}
    for o in db.scalars(select(m.Officer).where(m.Officer.unit_id.in_(p.unit_ids), m.Officer.active.is_(True)).order_by(m.Officer.id)):
        officers.setdefault(o.category, o)
    out = [{"category": c, "icon": category_info(c)["icon"], "open": n, "overdue": int(d or 0),
            "officer": officers[c].name if c in officers else None,
            "phone": officers[c].phone if c in officers else None} for c, n, d in rows]
    return sorted(out, key=lambda x: (-x["overdue"], -x["open"]))


# ------------------------------------------------- escalation
class EscalateIn(BaseModel):
    reason: str | None = Field(None, max_length=1000)


@router.post("/letters/{letter_id}/escalate", status_code=201)
def escalate(letter_id: int, body: EscalateIn, p: Principal = Depends(senior), db: Session = Depends(get_db, scope="function")):
    l = _get_visible(db, p, letter_id)
    if l.state != "ready" or l.erased_at or l.status == "Resolved":
        raise HTTPException(409, "यह मामला आगे नहीं भेजा जा सकता · This case can't be escalated")
    db.merge(m.Escalation(letter_id=l.id, unit_id=l.unit_id, user_id=p.user.id,
                          reason=(body.reason or "").strip() or None, at=m.utcnow(), closed_at=None))
    audit(db, "letter.escalated", unit_id=l.unit_id, user_id=p.user.id, target=l.case_no)
    emit(db, l.unit_id, "letter.updated", l.id)
    return {"ok": True}


@router.post("/letters/{letter_id}/escalate/close")
def close_escalation(letter_id: int, p: Principal = Depends(senior), db: Session = Depends(get_db, scope="function")):
    l = _get_visible(db, p, letter_id)
    e = db.get(m.Escalation, l.id)
    if not e or e.closed_at:
        raise HTTPException(404, "Not found")
    e.closed_at = m.utcnow()
    audit(db, "letter.escalation_closed", unit_id=l.unit_id, user_id=p.user.id, target=l.case_no)
    emit(db, l.unit_id, "letter.updated", l.id)
    return {"ok": True}


@router.get("/escalations")
def escalations(p: Principal = Depends(senior), db: Session = Depends(get_db, scope="function")):
    rows = db.scalars(select(m.Letter).join(m.Escalation, m.Escalation.letter_id == m.Letter.id).where(
        m.Escalation.unit_id.in_(p.unit_ids), m.Escalation.closed_at.is_(None), m.Letter.status != "Resolved")
        .order_by(m.Escalation.at))
    return [letter_out(l) for l in rows]


# ------------------------------------------------- consent
class ConsentIn(BaseModel):
    status: str = Field(pattern="^(given|withdrawn)$")


@router.post("/letters/{letter_id}/consent")
def set_consent(letter_id: int, body: ConsentIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    l = _get_visible(db, p, letter_id)
    if l.erased_at:
        raise HTTPException(409, "This case's personal data was already erased")
    if body.status == "withdrawn" and p.role == "clerk":
        raise HTTPException(403, "सहमति वापसी SDO दर्ज करें · Only the SDO can record a withdrawal")
    db.merge(m.Consent(letter_id=l.id, unit_id=l.unit_id, user_id=p.user.id, status=body.status, at=m.utcnow()))
    if body.status == "withdrawn":
        erase_personal_data(db, l)
    audit(db, f"consent.{body.status}", unit_id=l.unit_id, user_id=p.user.id, target=l.case_no)
    emit(db, l.unit_id, "letter.updated", l.id)
    return {"ok": True}


# ------------------------------------------------- licence
class LicenceIn(BaseModel):
    office_id: int
    valid_until: date
    yearly_fee: int = Field(ge=0, le=100_000_000)


@router.post("/licences")
def set_licence(body: LicenceIn, p: Principal = Depends(require_role("admin")), db: Session = Depends(get_db, scope="function")):
    ensure_visible(p, body.office_id)
    db.merge(m.Licence(unit_id=body.office_id, valid_until=body.valid_until, yearly_fee=body.yearly_fee))
    audit(db, "licence.changed", unit_id=body.office_id, user_id=p.user.id)
    return {"ok": True}
