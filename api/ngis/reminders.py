"""Prepares reminder emails for replies that are overdue. Run by the worker.
It only writes drafts; sending is always a person's decision."""
from __future__ import annotations

from sqlalchemy import select

from . import drafts, features
from . import models as m
from .database import session_scope


def prepare(limit: int = 50) -> int:
    with session_scope(unit_ids=None) as db:
        due = []
        for f, l in db.execute(select(m.Followup, m.Letter).join(m.Letter, m.Letter.id == m.Followup.letter_id).where(
                m.Followup.replied_at.is_(None), m.Followup.expect_by < m.ist_date(),
                m.Letter.status != "Resolved", m.Letter.erased_at.is_(None))):
            r = db.get(m.Reminder, f.id)
            if (r and r.for_sent_at == f.sent_at) or not features.enabled(db, l.unit_id, "followups"):
                continue
            due.append((f.id, f.sent_at, l.id, drafts.fields_for(db, l), drafts.template(l, "reminder", "hi")))
            if len(due) >= limit:
                break
    made = 0
    for fid, sent_at, lid, fields, fallback in due:   # no connection held while a model writes
        text = drafts.draft(fields, "reminder", "hi")
        with session_scope(unit_ids=None) as db:
            f, l = db.get(m.Followup, fid), db.get(m.Letter, lid)
            if not f or f.replied_at or f.sent_at != sent_at or l.erased_at:
                continue
            db.merge(m.Reminder(followup_id=fid, unit_id=l.unit_id, letter_id=lid, for_sent_at=sent_at,
                                subject=f"स्मरण पत्र: शिकायत {l.case_no}", body=text or fallback, ai=text is not None))
            made += 1
    return made
