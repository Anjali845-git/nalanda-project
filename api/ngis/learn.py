"""Learning from people, and measuring how often the AI was right.

No model is trained. When a new letter closely matches letters a person has
already sorted in this office, the office's own decision is reused.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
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


def accuracy(db: Session, unit_ids: list[int], days: int = 30) -> dict:
    """Judged only on letters a person checked: the first verdict on each is
    what counts. Unchecked letters are reported, never assumed correct."""
    since = m.utcnow() - timedelta(days=days)
    rows = db.execute(select(m.Correction.letter_id, m.Correction.field, m.Correction.old_value)
                      .where(m.Correction.unit_id.in_(unit_ids), m.Correction.at >= since,
                             m.Correction.field.in_(("category", "confirmed")))
                      .order_by(m.Correction.id)).all()
    first: dict[int, tuple[str, str | None]] = {}
    for lid, field, old in rows:
        first.setdefault(lid, (field, old))
    checked = len(first)
    right = sum(f == "confirmed" for f, _ in first.values())
    wrong: dict[str, int] = defaultdict(int)
    for f, old in first.values():
        if f == "category":
            wrong[old or "—"] += 1
    total = len(db.scalars(select(m.Letter.id).where(
        m.Letter.unit_id.in_(unit_ids), m.Letter.received_at >= since, m.Letter.state == "ready")).all())
    return {"days": days, "letters": total, "checked": checked, "right": right,
            "percent": round(100 * right / checked) if checked else None,
            "most_corrected": sorted(wrong.items(), key=lambda x: -x[1])[:3]}
