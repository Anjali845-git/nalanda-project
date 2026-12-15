"""Live updates for the desktop (Server-Sent Events).

The browser keeps one connection open; when a phone uploads a letter, or the
AI finishes reading it, the desktop hears about it within about a second.
SSE (not WebSockets) because it is plain HTTP: it passes office proxies and
reconnects by itself, resuming from Last-Event-ID so nothing is missed.

Events are read from the database, so this works with any number of API
servers. (Upgrade path at large scale: Postgres LISTEN/NOTIFY.)
"""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..database import session_scope
from ..deps import Principal, current_principal, get_db

router = APIRouter(prefix="/api", tags=["events"])
POLL_SECONDS = 1.0
HEARTBEAT_SECONDS = 15


def _latest_id(unit_ids: list[int]) -> int:
    with session_scope(unit_ids) as db:
        return db.scalar(select(func.max(m.Event.id)).where(m.Event.unit_id.in_(unit_ids))) or 0


def _fetch(unit_ids: list[int], after: int) -> list[tuple[int, str, int | None]]:
    with session_scope(unit_ids) as db:
        rows = db.execute(select(m.Event.id, m.Event.kind, m.Event.letter_id)
                          .where(m.Event.unit_id.in_(unit_ids), m.Event.id > after)
                          .order_by(m.Event.id).limit(200)).all()
        return [tuple(r) for r in rows]


@router.get("/events")
async def events(request: Request, p: Principal = Depends(current_principal),
                 db: Session = Depends(get_db, scope="function"),
                 last_event_id: str | None = Header(default=None)):
    unit_ids = list(p.unit_ids)
    # This response stays open for hours. Hand the login-check connection back
    # to the pool now, or every open desktop would hold one the whole time.
    db.commit()
    try:
        cursor = int(last_event_id) if last_event_id else None
    except ValueError:
        cursor = None
    if cursor is None:
        cursor = await run_in_threadpool(_latest_id, unit_ids)

    async def stream():
        nonlocal cursor
        yield "retry: 3000\n\n"
        idle = 0.0
        while not await request.is_disconnected():
            rows = await run_in_threadpool(_fetch, unit_ids, cursor)
            for eid, kind, letter_id in rows:
                cursor = eid
                yield f"id: {eid}\nevent: {kind}\ndata: {json.dumps({'letter_id': letter_id})}\n\n"
            if rows:
                idle = 0.0
            else:
                idle += POLL_SECONDS
                if idle >= HEARTBEAT_SECONDS:
                    idle = 0.0
                    yield ": keep-alive\n\n"
            await asyncio.sleep(POLL_SECONDS)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
