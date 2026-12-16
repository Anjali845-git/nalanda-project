"""Letter lifecycle, shared by the routers and the worker."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import features, learn
from . import models as m
from .config import settings
from .deps import audit, emit
from .ocr import OcrResult
from .sorting import category_info, due_date, sort_letter
from .storage import storage


def assign_case_no(db: Session, letter: m.Letter) -> None:
    """From the DB-generated id inside the same transaction, so two clerks
    saving at the same moment can never get the same number."""
    if letter.case_no:
        return
    db.flush()
    unit = db.get(m.Unit, letter.unit_id)
    letter.case_no = f"{unit.code}-{letter.received_at:%Y}-{letter.id:06d}"


def enqueue(db: Session, kind: str, letter_id: int) -> None:
    db.add(m.Job(kind=kind, letter_id=letter_id))


def apply_text(db: Session, letter: m.Letter, text: str, ocr: OcrResult | None = None) -> None:
    """Sort the letter and set its deadline. OCR-extracted fields win over the
    keyword extractor, which only guesses from patterns."""
    s = sort_letter(text)
    # A person already filed this photo under a department: their choice stands.
    filed = (letter.category, letter.department, letter.priority, letter.due_on) if letter.state == "ready" else None
    letter.transcription = text
    letter.category = s["category"]
    letter.department = s["department"]
    letter.priority = s["priority"]
    letter.sort_confidence = s["sort_confidence"]
    letter.needs_review = s["needs_review"]
    letter.block = s["block"] or (ocr.block if ocr else None)
    letter.village = (ocr.village if ocr and ocr.village else None) or s["village"]
    letter.complainant_name = (ocr.complainant_name if ocr and ocr.complainant_name else None) or s["complainant_name"]
    if ocr:
        letter.complainant_phone = ocr.complainant_phone
        letter.summary_en = ocr.summary_en
        letter.letter_date = ocr.letter_date
        letter.ocr_confidence = ocr.legibility
    if filed:
        letter.category, letter.department, letter.priority, letter.due_on = filed
        letter.needs_review, letter.error = False, None
        return
    if features.enabled(db, letter.unit_id, "learning"):
        hit = learn.suggest_category(db, letter)
        if hit and hit != letter.category:
            # A person sorted a near-identical letter this way. Follow them,
            # but still ask for a check.
            letter.category, letter.needs_review = hit, True
            letter.department = category_info(hit)["department"]
            audit(db, "letter.sorted_from_corrections", unit_id=letter.unit_id, target=str(letter.id))
    letter.due_on = due_date(db, letter.unit_id, m.ist_date(letter.received_at), letter.category, letter.priority)
    letter.state = "ready"
    letter.error = None
    assign_case_no(db, letter)


PERSONAL_FIELDS = ("transcription", "complainant_name", "complainant_phone", "village")


def erase_personal_data(db: Session, letter: m.Letter) -> None:
    """Right to erasure / retention: wipe who-and-what, keep the statistics
    (category, block, dates, status) that the district reports rely on."""
    if letter.image_key:
        storage.delete(db, letter.image_key)
    for f in ("image_key", "transcription", "complainant_name", "complainant_phone",
              "village", "summary_en", "letter_date"):
        setattr(letter, f, None)
    # Copies count too: the edit history and translations hold the same text.
    # The history rows stay (who changed which field, when), without the words.
    db.execute(update(m.Correction).where(m.Correction.letter_id == letter.id,
                                          m.Correction.field.in_(PERSONAL_FIELDS))
               .values(old_value=None, new_value=None))
    db.execute(delete(m.Translation).where(m.Translation.letter_id == letter.id))
    db.execute(update(m.Followup).where(m.Followup.letter_id == letter.id).values(note=None))
    db.execute(delete(m.LetterVector).where(m.LetterVector.letter_id == letter.id))
    db.execute(delete(m.DraftExample).where(m.DraftExample.letter_id == letter.id))
    db.execute(delete(m.Reminder).where(m.Reminder.letter_id == letter.id))
    db.execute(update(m.Escalation).where(m.Escalation.letter_id == letter.id).values(reason=None))
    letter.erased_at = m.utcnow()
    audit(db, "letter.erased", unit_id=letter.unit_id, target=letter.case_no)


def run_retention(db: Session) -> int:
    cutoff = m.utcnow() - timedelta(days=settings.retention_days)
    due = db.scalars(select(m.Letter).where(
        m.Letter.status == "Resolved", m.Letter.resolved_at < cutoff,
        m.Letter.erased_at.is_(None))).all()
    for letter in due:
        erase_personal_data(db, letter)
    # The live-update feed only needs recent history.
    db.execute(delete(m.Event).where(m.Event.at < m.utcnow() - timedelta(days=2)))
    return len(due)


def mark(db: Session, letter: m.Letter, kind: str) -> None:
    emit(db, letter.unit_id, kind, letter.id)

