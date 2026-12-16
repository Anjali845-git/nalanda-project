"""Sorting and deadlines.

Sorting runs entirely on our own server using the repo's keyword classifier
(classifier.py, shared with the Streamlit app) — no letter text is sent out
to decide the category.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta

from .config import REPO_DIR

if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))
import classifier  # noqa: E402  (repo-root module, single source of truth)

CATEGORIES = list(classifier.SCHEMA)

# Target days to resolve, by category. PLACEHOLDERS for the pilot: confirm
# with the SDO office. Bihar's Lok Shikayat Nivaran Adhikar Adhiniyam (2015)
# sets an outer limit for grievance disposal; offices usually aim well inside it.
SLA_DAYS = {
    "Water / Jal": 7,
    "Electricity / Bijli": 7,
    "Health / Swasthya": 7,
    "Ration / PDS": 15,
    "Roads / Sadak": 30,
    "Pension / Samajik Suraksha": 30,
    "MGNREGA / Rozgar": 15,
    "Education / Shiksha": 30,
    "Land / Bhumi": 45,
    "Other / Anya": 30,
}
HIGH_PRIORITY_MAX_DAYS = 3
REVIEW_BELOW_CONFIDENCE = 0.30


def sort_letter(text: str) -> dict:
    r = classifier.classify_complaint(text or "")
    priority = "High" if r["priority"] == "High" else "Medium"
    return {
        "category": r["category"],
        "department": r["department"],
        "priority": priority,
        "sort_confidence": r["confidence"],
        "block": None if r["block"] == "Unknown" else r["block"],
        "village": None if r["village"] == "Unknown" else r["village"],
        "complainant_name": None if r["complainant_name"] == "Unknown" else r["complainant_name"],
        "needs_review": r["category"] == "Other / Anya" or r["confidence"] < REVIEW_BELOW_CONFIDENCE,
    }


def days_for(db, unit_id: int, category: str | None) -> int:
    """The office's own target for this category, or the built-in default."""
    from . import models as m
    rule = db.get(m.DeadlineRule, (unit_id, category)) if category else None
    return rule.days if rule else SLA_DAYS.get(category or "", 30)


def due_date(db, unit_id: int, received: date, category: str | None, priority: str) -> date:
    days = days_for(db, unit_id, category)
    if priority == "High":
        days = min(days, HIGH_PRIORITY_MAX_DAYS)
    return received + timedelta(days=days)


def category_info(category: str) -> dict:
    s = classifier.SCHEMA.get(category, {})
    return {
        "category": category,
        "icon": s.get("icon", "📄"),
        "department": s.get("department"),
        "jurisdiction": s.get("jurisdiction"),
        "central_schemes": s.get("central_schemes", []),
        "bihar_schemes": s.get("bihar_schemes", []),
        "sla_days": SLA_DAYS.get(category, 30),
    }
