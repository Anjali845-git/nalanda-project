"""Phase 3: is everything working (monitoring), and what was used (billing)."""
from __future__ import annotations

import time
from collections import deque
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import geo, llm, ocr
from .. import models as m
from ..deps import Principal, get_db, require_role

router = APIRouter(prefix="/api", tags=["reports"])

# The last few thousand API calls handled by this server process.
_recent: deque[tuple[float, int]] = deque(maxlen=5000)
_started = time.time()


def record(seconds: float, status: int) -> None:
    _recent.append((seconds, status))


def server_stats() -> dict:
    times = sorted(t for t, _ in _recent)
    return {"requests": len(times), "errors": sum(s >= 500 for _, s in _recent),
            "p95_ms": round(times[int(len(times) * .95)] * 1000) if times else None,
            "up_minutes": int((time.time() - _started) / 60)}


@router.get("/status")
def status(p: Principal = Depends(require_role("admin", "sdo")), db: Session = Depends(get_db, scope="function")):
    mine = m.Letter.unit_id.in_(p.unit_ids)
    jobs = dict(db.execute(select(m.Job.state, func.count()).join(m.Letter, m.Letter.id == m.Job.letter_id)
                           .where(mine, m.Job.state.in_(("queued", "running", "failed"))).group_by(m.Job.state)).all())
    by_state = dict(db.execute(select(m.Letter.state, func.count()).where(mine).group_by(m.Letter.state)).all())
    out = {
        "ai_reading": ocr.available(), "ai_text": llm.get() is not None,
        "photos_in_queue": jobs.get("queued", 0) + jobs.get("running", 0),
        "reads_failed": jobs.get("failed", 0),
        "need_department": by_state.get("needs_text", 0) + by_state.get("failed", 0),
        "letters": sum(by_state.values()),
    }
    if p.role == "admin":   # server-wide numbers aren't one office's business
        out["server"] = server_stats()
    return out


def _month(value: str | None) -> tuple[date, datetime, datetime]:
    today = m.ist_date()
    first = date.fromisoformat(value + "-01") if value else today.replace(day=1)
    nxt = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    utc = lambda d: datetime.combine(d, datetime.min.time()) - m.IST  # noqa: E731 — midnight in India
    return first, utc(first), utc(nxt)


@router.get("/statement")
def statement(month: str | None = Query(None, pattern=r"^20\d\d-(0[1-9]|1[0-2])$"),
              p: Principal = Depends(require_role("admin", "sdo")), db: Session = Depends(get_db, scope="function")):
    """One month of use per office: what an invoice or a renewal talk needs."""
    first, start, end = _month(month)
    nxt = date(first.year + first.month // 12, first.month % 12 + 1, 1)

    def per_office(*where) -> dict[int, int]:
        return dict(db.execute(select(m.Letter.unit_id, func.count())
                               .where(m.Letter.unit_id.in_(p.unit_ids), *where).group_by(m.Letter.unit_id)).all())

    received = per_office(m.Letter.received_at >= start, m.Letter.received_at < end)
    resolved = per_office(m.Letter.resolved_at >= start, m.Letter.resolved_at < end)
    ai: dict[int, dict[str, int]] = {}
    for unit, kind, n in db.execute(select(m.AiUsage.unit_id, m.AiUsage.kind, func.sum(m.AiUsage.calls)).where(
            m.AiUsage.unit_id.in_(p.unit_ids), m.AiUsage.day >= first, m.AiUsage.day < nxt)
            .group_by(m.AiUsage.unit_id, m.AiUsage.kind)):
        ai.setdefault(unit, {})[kind] = int(n)
    lic = {x.unit_id: {"valid_until": x.valid_until, "yearly_fee": x.yearly_fee}
           for x in db.scalars(select(m.Licence).where(m.Licence.unit_id.in_(p.unit_ids)))}
    offices = db.scalars(select(m.Unit).where(m.Unit.id.in_(p.unit_ids), m.Unit.kind == "subdivision").order_by(m.Unit.name))
    return {"month": f"{first:%Y-%m}", "offices": [{
        "id": u.id, "name": u.name, "name_hi": u.name_hi, "code": u.code, "licence": lic.get(u.id),
        "received": received.get(u.id, 0), "resolved": resolved.get(u.id, 0),
        "ai": {k: ai.get(u.id, {}).get(k, 0) for k in ("read", "translate", "draft", "assist")},
    } for u in offices]}


@router.get("/analytics")
def analytics(p: Principal = Depends(require_role("admin", "sdo")), db: Session = Depends(get_db, scope="function")):
    """The picture of the subdivision: where letters come from, where they go, how many per month."""
    today = m.ist_date()
    rows = db.execute(select(m.Letter.block, m.Letter.category, m.Letter.department, m.Letter.priority,
                             m.Letter.status, m.Letter.due_on, m.Letter.received_at, m.Letter.resolved_at)
                      .where(m.Letter.unit_id.in_(p.unit_ids), m.Letter.state == "ready")).all()
    blocks = {b: {"block": b, "total": 0, "urgent": 0, "open": 0, "late": 0} for b in geo.HILSA_BLOCKS}
    unplaced = 0
    flow: dict[tuple[str, str], int] = {}
    months: dict[str, dict[str, int]] = {}
    ten_months_ago = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    for block, cat, dept, prio, status, due, received, resolved in rows:
        b = blocks.get(geo.canonical_block(block) or "")
        if b is None:
            unplaced += 1
        else:
            b["total"] += 1
            b["urgent"] += prio == "High"
            if status != "Resolved":
                b["open"] += 1
                b["late"] += bool(due and due < today)
        if cat and dept:
            flow[(cat, dept)] = flow.get((cat, dept), 0) + 1
        r_date = (received + m.IST).date()
        months.setdefault(r_date.strftime("%Y-%m"), {"received": 0, "resolved": 0})["received"] += 1
        if resolved:
            months.setdefault((resolved + m.IST).strftime("%Y-%m"), {"received": 0, "resolved": 0})["resolved"] += 1
    last6 = []
    y, mo = today.year, today.month
    for _ in range(6):
        last6.append(f"{y}-{mo:02d}")
        y, mo = (y, mo - 1) if mo > 1 else (y - 1, 12)
    return {"blocks": list(blocks.values()), "unplaced": unplaced,
            "flow": [{"category": c, "department": d, "n": n} for (c, d), n in sorted(flow.items(), key=lambda kv: -kv[1])],
            "months": [{"month": k, **months.get(k, {"received": 0, "resolved": 0})} for k in reversed(last6)],
            "total": len(rows)}
