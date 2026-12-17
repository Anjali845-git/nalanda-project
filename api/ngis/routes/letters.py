"""Letters: capture (phone or desktop), the case list, one case, corrections."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from .. import features, mail, ocr, translate
from .. import models as m
from ..config import settings
from ..deps import Principal, audit, current_device, current_principal, emit, ensure_visible, get_db
from ..letters import apply_text, assign_case_no, enqueue
from ..sorting import CATEGORIES, category_info, days_for, due_date
from ..storage import BadImage, normalise_image, storage

router = APIRouter(prefix="/api", tags=["letters"])

DUE_SOON_DAYS = 3


def _parse_uuid(value: str | None) -> str:
    try:
        return str(uuid.UUID(value)) if value else str(uuid.uuid4())
    except ValueError:
        raise HTTPException(422, "Bad client id")


def _parse_ts(value: str | None) -> datetime:
    """Phone's capture time → naive UTC. Falls back to 'now' if missing/bad."""
    if not value:
        return m.utcnow()
    try:
        ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return m.utcnow()
    if ts.tzinfo is not None:
        ts = (ts - ts.utcoffset()).replace(tzinfo=None)
    # A phone with a wrong clock must not create letters "from the future".
    return min(ts, m.utcnow())


def _store_photo(db: Session, *, unit_id: int, file: UploadFile, client_uuid: str | None,
                       captured_at: str | None, source: str, device_id: int | None,
                       user_id: int | None) -> tuple[m.Letter, bool]:
    cid = _parse_uuid(client_uuid)
    existing = db.scalar(select(m.Letter).where(m.Letter.unit_id == unit_id,
                                                m.Letter.client_uuid == cid))
    if existing:  # offline re-send of a photo we already have
        return existing, False
    raw = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(raw) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Photo is larger than {settings.max_upload_mb} MB")
    try:
        jpeg = normalise_image(raw)
    except BadImage:
        raise HTTPException(422, "That file is not a photo")
    letter = m.Letter(unit_id=unit_id, client_uuid=cid, source=source, state="queued",
                      image_key=storage.put(db, unit_id, jpeg), captured_at=_parse_ts(captured_at),
                      device_id=device_id, created_by=user_id)
    db.add(letter)
    db.flush()
    enqueue(db, "read_letter", letter.id)
    emit(db, unit_id, "letter.created", letter.id)
    audit(db, "letter.captured", unit_id=unit_id, user_id=user_id, device_id=device_id,
          target=str(letter.id), detail={"source": source})
    return letter, True


def letter_out(l: m.Letter, full: bool = False) -> dict:
    today = m.ist_date()
    d = {
        "id": l.id, "case_no": l.case_no, "state": l.state, "source": l.source,
        "status": l.status, "priority": l.priority, "category": l.category,
        "icon": category_info(l.category)["icon"] if l.category else "📄",
        "department": l.department, "block": l.block, "village": l.village,
        "complainant_name": l.complainant_name, "summary_en": l.summary_en,
        "needs_review": l.needs_review, "received_at": l.received_at,
        "due_on": l.due_on, "office_id": l.unit_id,
        "days_left": (l.due_on - today).days if l.due_on and l.status != "Resolved" else None,
        "has_image": bool(l.image_key), "erased": l.erased_at is not None,
        "error": l.error,
    }
    if full:
        d.update({
            "transcription": l.transcription, "complainant_phone": l.complainant_phone,
            "letter_date": l.letter_date, "ocr_confidence": l.ocr_confidence,
            "sort_confidence": l.sort_confidence, "resolved_at": l.resolved_at,
            "captured_at": l.captured_at,
            "category_info": category_info(l.category) if l.category else None,
        })
    return d


# ---------------------------------------------------------------- capture
@router.post("/capture", status_code=201)
def capture_from_phone(file: UploadFile = File(...), client_uuid: str | None = Form(None),
                             captured_at: str | None = Form(None),
                             dev: m.Device = Depends(current_device), db: Session = Depends(get_db, scope="function")):
    letter, created = _store_photo(db, unit_id=dev.unit_id, file=file, client_uuid=client_uuid,
                                         captured_at=captured_at, source="phone",
                                         device_id=dev.id, user_id=None)
    return {"id": letter.id, "created": created}


@router.post("/letters/upload", status_code=201)
def upload_from_desktop(file: UploadFile = File(...), client_uuid: str | None = Form(None),
                              office_id: int | None = Form(None),
                              p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    unit_id = office_id or p.user.unit_id
    ensure_visible(p, unit_id)
    letter, created = _store_photo(db, unit_id=unit_id, file=file, client_uuid=client_uuid,
                                         captured_at=None, source="desktop", device_id=None,
                                         user_id=p.user.id)
    return {"id": letter.id, "created": created}


class TypedIn(BaseModel):
    text: str = Field(min_length=10, max_length=20000)
    office_id: int | None = None


@router.post("/letters/typed", status_code=201)
def typed_letter(body: TypedIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    unit_id = body.office_id or p.user.unit_id
    ensure_visible(p, unit_id)
    letter = m.Letter(unit_id=unit_id, source="typed", created_by=p.user.id)
    db.add(letter)
    db.flush()
    apply_text(db, letter, body.text.strip())
    emit(db, unit_id, "letter.created", letter.id)
    audit(db, "letter.typed", unit_id=unit_id, user_id=p.user.id, target=letter.case_no)
    return letter_out(letter, full=True)


# ---------------------------------------------------------------- reading
def _scoped(p: Principal):
    return select(m.Letter).where(m.Letter.unit_id.in_(p.unit_ids))


@router.get("/summary")
def summary(p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    today = m.ist_date()
    base = select(func.count()).select_from(m.Letter).where(m.Letter.unit_id.in_(p.unit_ids))
    open_ = base.where(m.Letter.status != "Resolved", m.Letter.state == "ready")
    start_of_day = datetime.combine(today, datetime.min.time()) - m.IST
    return {
        "today_new": db.scalar(base.where(m.Letter.received_at >= start_of_day)),
        "due_soon": db.scalar(open_.where(m.Letter.due_on >= today,
                                          m.Letter.due_on <= today + timedelta(days=DUE_SOON_DAYS))),
        "overdue": db.scalar(open_.where(m.Letter.due_on < today)),
        "open": db.scalar(open_),
        "needs_you": db.scalar(base.where(or_(
            m.Letter.state.in_(("needs_text", "failed")),
            (m.Letter.needs_review.is_(True)) & (m.Letter.state == "ready") & (m.Letter.status != "Resolved")))),
        "reading": db.scalar(base.where(m.Letter.state.in_(("queued", "reading")))),
        "resolved_30d": db.scalar(base.where(m.Letter.status == "Resolved",
                                             m.Letter.resolved_at >= m.utcnow() - timedelta(days=30))),
        # the original demo's Today's Brief figures
        "total": db.scalar(base.where(m.Letter.state == "ready")),
        "high": db.scalar(base.where(m.Letter.state == "ready", m.Letter.priority == "High")),
        "pending": db.scalar(base.where(m.Letter.state == "ready", m.Letter.status == "Open")),
        "resolved_all": db.scalar(base.where(m.Letter.state == "ready", m.Letter.status == "Resolved")),
        "top_block": _top(db, p, m.Letter.block), "top_category": _top(db, p, m.Letter.category),
    }


def _top(db: Session, p: Principal, col):
    row = db.execute(select(col, func.count()).where(m.Letter.unit_id.in_(p.unit_ids), m.Letter.state == "ready", col.is_not(None))
                     .group_by(col).order_by(func.count().desc()).limit(1)).first()
    return row[0] if row else None


@router.get("/letters")
def list_letters(view: str = Query("today", pattern="^(today|open|overdue|needs_you|recent|resolved|all)$"),
                 q: str | None = Query(None, max_length=100),
                 category: str | None = None,
                 priority: str | None = Query(None, pattern="^(High|Medium|Low)$"),
                 block: str | None = Query(None, max_length=60),
                 status: str | None = Query(None, pattern="^(Open|In Progress|Resolved)$"),
                 date_from: date | None = None, date_to: date | None = None,
                 sort: str | None = Query(None, pattern="^oldest$"),
                 limit: int = Query(50, ge=1, le=200), before_id: int | None = None,
                 p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    today = m.ist_date()
    stmt = _scoped(p)
    open_ready = (m.Letter.status != "Resolved") & (m.Letter.state == "ready")
    if view == "today":  # the work list: overdue + due soon, most urgent first
        stmt = stmt.where(open_ready, m.Letter.due_on <= today + timedelta(days=DUE_SOON_DAYS))
    elif view == "open":
        stmt = stmt.where(open_ready)
    elif view == "overdue":
        stmt = stmt.where(open_ready, m.Letter.due_on < today)
    elif view == "needs_you":
        stmt = stmt.where(or_(m.Letter.state.in_(("needs_text", "failed")),
                              (m.Letter.needs_review.is_(True)) & open_ready))
    elif view == "resolved":
        stmt = stmt.where(m.Letter.status == "Resolved")
    if category:
        stmt = stmt.where(m.Letter.category == category)
    if priority:
        stmt = stmt.where(m.Letter.priority == priority)
    if block:
        stmt = stmt.where(m.Letter.block == block)
    if status:
        stmt = stmt.where(m.Letter.status == status)
    if date_from:
        stmt = stmt.where(m.Letter.received_at >= datetime.combine(date_from, datetime.min.time()) - m.IST)
    if date_to:
        stmt = stmt.where(m.Letter.received_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()) - m.IST)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(m.Letter.case_no.ilike(like), m.Letter.transcription.ilike(like),
                              m.Letter.complainant_name.ilike(like), m.Letter.village.ilike(like),
                              m.Letter.block.ilike(like), m.Letter.summary_en.ilike(like)))
    if before_id:
        stmt = stmt.where(m.Letter.id > before_id if sort == "oldest" else m.Letter.id < before_id)
    if sort == "oldest":     # the original demo's "oldest unresolved first"
        stmt = stmt.order_by(m.Letter.received_at.asc(), m.Letter.id.asc())
    elif view in ("today", "open", "overdue"):
        high_first = case((m.Letter.priority == "High", 0), else_=1)
        stmt = stmt.order_by(m.Letter.due_on.asc(), high_first, m.Letter.id.desc())
    else:
        stmt = stmt.order_by(m.Letter.id.desc())
    rows = db.scalars(stmt.limit(limit)).all()
    return [letter_out(r) for r in rows]


def _get_visible(db: Session, p: Principal, letter_id: int) -> m.Letter:
    letter = db.get(m.Letter, letter_id)
    if not letter:
        raise HTTPException(404, "Not found")
    ensure_visible(p, letter.unit_id)
    return letter


def current_translation(db: Session, letter: m.Letter, lang: str | None = None) -> dict | None:
    """The saved translation, unless the letter's text has changed since."""
    if not letter.transcription:
        return None
    lang = lang or ("en" if translate.is_hindi(letter.transcription) else "hi")
    t = db.get(m.Translation, (letter.id, lang))
    if not t or t.source_hash != translate.source_hash(letter.transcription):
        return None
    return {"lang": t.lang, "text": t.text, "complete": t.complete}


@router.get("/letters/{letter_id}")
def get_letter(letter_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    letter = _get_visible(db, p, letter_id)
    history = db.scalars(select(m.Correction).where(m.Correction.letter_id == letter.id)
                         .order_by(m.Correction.at.desc()).limit(50)).all()
    out = letter_out(letter, full=True)
    out["features"] = features.for_unit(db, letter.unit_id)
    out["features"]["translate"] &= translate.available()
    out["features"]["send_email"] = mail.configured()
    esc_ = db.get(m.Escalation, letter.id)
    out["escalation"] = {"reason": esc_.reason, "at": esc_.at} if esc_ and not esc_.closed_at else None
    consent = db.get(m.Consent, letter.id)
    out["consent"] = consent.status if consent else None
    out["translation"] = current_translation(db, letter)
    out["history"] = [{"field": c.field, "old": c.old_value, "new": c.new_value, "at": c.at}
                      for c in history]
    return out


@router.get("/letters/{letter_id}/image")
def letter_image(letter_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    letter = _get_visible(db, p, letter_id)
    if not letter.image_key:
        raise HTTPException(404, "No photo")
    audit(db, "letter.photo_viewed", unit_id=letter.unit_id, user_id=p.user.id, target=str(letter.id))
    return Response(storage.get(db, letter.image_key), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=3600"})


class LetterPatch(BaseModel):
    transcription: str | None = Field(None, min_length=10, max_length=20000)
    category: str | None = None
    priority: str | None = None
    status: str | None = None
    block: str | None = None
    village: str | None = None
    complainant_name: str | None = None
    complainant_phone: str | None = None


@router.patch("/letters/{letter_id}")
def update_letter(letter_id: int, body: LetterPatch, p: Principal = Depends(current_principal),
                  db: Session = Depends(get_db, scope="function")):
    letter = _get_visible(db, p, letter_id)
    if letter.erased_at:
        raise HTTPException(409, "This case's personal data was erased under the retention policy")
    changes = body.model_dump(exclude_unset=True)

    def record(field: str, old, new):
        if str(old or "") != str(new or ""):
            db.add(m.Correction(unit_id=letter.unit_id, letter_id=letter.id, user_id=p.user.id,
                                field=field, old_value=None if old is None else str(old),
                                new_value=None if new is None else str(new)))

    if "transcription" in changes:
        record("transcription", letter.transcription, changes["transcription"])
        if letter.state != "ready" or not letter.transcription:
            # Clerk typed the letter for a photo we couldn't read: sort it now.
            apply_text(db, letter, changes.pop("transcription"))
        else:
            letter.transcription = changes.pop("transcription")
    if "category" in changes:
        cat = changes.pop("category")
        if not _known(db, letter.unit_id, cat):
            raise HTTPException(422, "Unknown category")
        record("category", letter.category, cat)
        letter.category = cat
        letter.department = category_info(cat)["department"]
        letter.needs_review = False
        letter.due_on = due_date(db, letter.unit_id, m.ist_date(letter.received_at), cat, letter.priority)
    if "priority" in changes:
        pr = changes.pop("priority")
        if pr not in m.PRIORITIES:
            raise HTTPException(422, "Unknown priority")
        record("priority", letter.priority, pr)
        letter.priority = pr
        letter.due_on = due_date(db, letter.unit_id, m.ist_date(letter.received_at), letter.category, pr)
    if "status" in changes:
        st = changes.pop("status")
        if st not in m.CASE_STATUSES:
            raise HTTPException(422, "Unknown status")
        if letter.state != "ready":
            raise HTTPException(409, "Finish reading the letter first")
        record("status", letter.status, st)
        letter.status = st
        letter.resolved_at = m.utcnow() if st == "Resolved" else None
    for field, value in changes.items():
        record(field, getattr(letter, field), value)
        setattr(letter, field, value or None)
    emit(db, letter.unit_id, "letter.updated", letter.id)
    audit(db, "letter.updated", unit_id=letter.unit_id, user_id=p.user.id, target=letter.case_no,
          detail={"fields": sorted(body.model_fields_set)})
    return letter_out(letter, full=True)


@router.post("/letters/{letter_id}/confirm")
def confirm_sorting(letter_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    """'Yes, the AI got it right' — clears the review flag; also a training signal."""
    letter = _get_visible(db, p, letter_id)
    letter.needs_review = False
    db.add(m.Correction(unit_id=letter.unit_id, letter_id=letter.id, user_id=p.user.id,
                        field="confirmed", old_value=letter.category, new_value=letter.category))
    emit(db, letter.unit_id, "letter.updated", letter.id)
    return letter_out(letter, full=True)


def _known(db: Session, unit_id: int, category: str | None) -> bool:
    return category in CATEGORIES or db.scalar(select(m.CustomCategory.id).where(
        m.CustomCategory.unit_id == unit_id, m.CustomCategory.name == category,
        m.CustomCategory.approved.is_(True))) is not None


class FileIn(BaseModel):
    category: str


@router.post("/letters/{letter_id}/file")
def file_photo(letter_id: int, body: FileIn, p: Principal = Depends(current_principal),
               db: Session = Depends(get_db, scope="function")):
    """No typing needed: a person looks at the photo and taps the department."""
    letter = _get_visible(db, p, letter_id)
    if letter.state not in ("needs_text", "failed") or not letter.image_key or letter.erased_at:
        raise HTTPException(409, "यह पत्र अभी इस तरह दर्ज नहीं हो सकता · This letter can't be filed this way")
    if not _known(db, letter.unit_id, body.category):
        raise HTTPException(422, "Unknown category")
    letter.category, letter.department = body.category, category_info(body.category)["department"]
    letter.due_on = due_date(db, letter.unit_id, m.ist_date(letter.received_at), body.category, letter.priority)
    letter.state, letter.needs_review, letter.error = "ready", False, None
    assign_case_no(db, letter)
    emit(db, letter.unit_id, "letter.updated", letter.id)
    audit(db, "letter.filed_from_photo", unit_id=letter.unit_id, user_id=p.user.id, target=letter.case_no)
    return letter_out(letter, full=True)


@router.post("/letters/{letter_id}/read")
def read_again(letter_id: int, p: Principal = Depends(current_principal),
               db: Session = Depends(get_db, scope="function")):
    letter = _get_visible(db, p, letter_id)
    if not letter.image_key or letter.transcription or letter.erased_at:
        raise HTTPException(409, "इस पत्र में पढ़ने को कुछ नहीं है · Nothing to read here")
    if not ocr.available():
        raise HTTPException(503, "AI अभी जुड़ा नहीं है · AI isn't connected yet")
    now = m.utcnow()
    waiting = db.scalar(select(m.Job.id).where(m.Job.letter_id == letter.id, m.Job.run_after <= now,
                                               m.Job.state.in_(("queued", "running"))).limit(1))
    if not waiting:
        enqueue(db, "read_letter", letter.id)
    return {"ok": True}


@router.get("/categories")
def categories(p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    own = db.scalars(select(m.CustomCategory.name).where(
        m.CustomCategory.unit_id.in_(p.unit_ids), m.CustomCategory.approved.is_(True)).order_by(m.CustomCategory.id))
    return [{**category_info(c), "sla_days": days_for(db, p.user.unit_id, c)} for c in [*CATEGORIES, *dict.fromkeys(own)]]
