"""Learning from people, and measuring how often the AI was right.

No model is trained. When a new letter closely matches letters a person has
already sorted in this office, the office's own decision is reused.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models as m
from .models import ist_date
from .similar import rank

MATCH_AT = 0.45        # same problem in mostly the same words
MAX_EXAMPLES = 300


def suggest_category(db: Session, letter: m.Letter) -> str | None:
    rows = db.execute(
        select(m.Letter.id, m.Letter.transcription, m.Letter.category)
        .where(m.Letter.unit_id == letter.unit_id, m.Letter.id != letter.id,
               m.Letter.transcription.is_not(None),
               m.Letter.id.in_(select(m.Correction.letter_id).where(
                   m.Correction.unit_id == letter.unit_id,
                   m.Correction.field.in_(("category", "confirmed")))))
        .order_by(m.Letter.id.desc()).limit(MAX_EXAMPLES)).all()
    cat = {r.id: r.category for r in rows}
    top = [(i, s) for i, s in rank(letter.transcription, {r.id: r.transcription for r in rows})[:3] if s >= MATCH_AT]
    votes: dict[str, float] = defaultdict(float)
    for i, s in top:
        votes[cat[i]] += s
    return max(votes, key=votes.get) if votes else None


def _month(ts: datetime) -> str:
    return f"{ist_date(ts):%Y-%m}"


def _percent(right: int, checked: int) -> int | None:
    return round(100 * right / checked) if checked else None


def accuracy(db: Session, unit_ids: list[int], days: int = 30, months: int = 6) -> dict:
    """Judged only on letters a person checked: the first verdict on each is
    what counts. Unchecked letters are reported, never assumed correct."""
    now = m.utcnow()
    since = now - timedelta(days=days)
    rows = db.execute(select(m.Correction.letter_id, m.Correction.field, m.Correction.old_value, m.Correction.at)
                      .where(m.Correction.unit_id.in_(unit_ids), m.Correction.field.in_(("category", "confirmed")))
                      .order_by(m.Correction.id)).all()
    first: dict[int, tuple] = {}
    for lid, field, old, at in rows:
        first.setdefault(lid, (field, old, at))
    recent = [v for v in first.values() if v[2] >= since]
    right = sum(f == "confirmed" for f, _, _ in recent)
    wrong: dict[str, int] = defaultdict(int)
    for f, old, _ in recent:
        if f == "category":
            wrong[old or "—"] += 1

    by_month: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for f, _, at in first.values():
        by_month[_month(at)][0] += 1
        by_month[_month(at)][1] += f == "confirmed"

    letters = select(func.count()).select_from(m.Letter).where(
        m.Letter.unit_id.in_(unit_ids), m.Letter.received_at >= since, m.Letter.state == "ready")
    # Only the AI writes summary_en. A fix with no old text was typed from
    # scratch, so it says nothing about how well the AI read.
    fixed = select(m.Correction.letter_id).where(
        m.Correction.unit_id.in_(unit_ids), m.Correction.field == "transcription",
        m.Correction.old_value.is_not(None))
    read = letters.where(m.Letter.summary_en.is_not(None))
    return {"days": days, "letters": db.scalar(letters), "checked": len(recent), "right": right,
            "percent": _percent(right, len(recent)),
            "most_corrected": sorted(wrong.items(), key=lambda x: -x[1])[:3],
            "read_by_ai": db.scalar(read), "reading_fixed": db.scalar(read.where(m.Letter.id.in_(fixed))),
            "months": [{"month": k, "checked": c, "right": r, "percent": _percent(r, c)}
                       for k, (c, r) in sorted(by_month.items())[-months:]]}
