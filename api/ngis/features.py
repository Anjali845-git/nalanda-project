"""Per-office switches, so each office can grow into features at its own pace."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m

DEFAULTS = {
    "duplicates": True,   # suggest letters about the same problem
    "learning": True,     # follow the office's own past corrections
    "whatsapp": True,     # share button (opens WhatsApp; nothing is sent by us)
    "translate": True,    # Hindi ↔ English on request (Gemini; names and numbers hidden)
    "followups": True,    # draft mail to the officer and track the reply
    "assistant": True,    # "what should I do next?" on a case
    # Off by default: the browser's speech service (Google, in Chrome) hears
    # the audio. An office must choose that knowingly.
    "voice": False,
}


def for_unit(db: Session, unit_id: int) -> dict[str, bool]:
    rows = db.execute(select(m.FeatureFlag.key, m.FeatureFlag.enabled)
                      .where(m.FeatureFlag.unit_id == unit_id)).all()
    return {**DEFAULTS, **{k: v for k, v in rows if k in DEFAULTS}}


def enabled(db: Session, unit_id: int, key: str) -> bool:
    return for_unit(db, unit_id)[key]
