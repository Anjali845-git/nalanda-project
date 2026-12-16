"""How much AI each office used today, with a ceiling on it.

Every paid call takes a slot first. When an office's slots for the day are
gone, the feature degrades instead of failing: photos wait to be typed,
drafts use the template, translation says to come back tomorrow.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from . import models as m
from .config import settings
from .database import is_postgres, session_scope


def limits() -> dict[str, int]:
    return {"read": settings.ai_daily_reads, "translate": settings.ai_daily_translations,
            "draft": settings.ai_daily_drafts, "assist": settings.ai_daily_assists,
            "search": settings.ai_daily_searches}


def take(unit_id: int, kind: str) -> bool:
    """Count one AI call against today's limit. False = limit reached.
    One atomic upsert, so simultaneous requests cannot slip past it."""
    cap = limits()[kind]
    if cap <= 0:
        return False
    insert = (postgresql if is_postgres() else sqlite).insert
    t = m.AiUsage
    stmt = insert(t).values(unit_id=unit_id, day=m.ist_date(), kind=kind, calls=1)
    stmt = stmt.on_conflict_do_update(index_elements=["unit_id", "day", "kind"],
                                      set_={"calls": t.calls + 1}, where=t.calls < cap).returning(t.calls)
    with session_scope(unit_ids=[unit_id]) as db:
        return db.scalar(stmt) is not None


def today(db: Session, unit_ids: list[int], unit_id: int) -> dict:
    used = dict(db.execute(select(m.AiUsage.kind, m.AiUsage.calls).where(
        m.AiUsage.unit_id == unit_id, m.AiUsage.unit_id.in_(unit_ids), m.AiUsage.day == m.ist_date())).all())
    return {k: {"used": used.get(k, 0), "limit": cap} for k, cap in limits().items()}
