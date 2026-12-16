"""Background worker: reads photographed letters with OCR, then sorts them.

Run as many as you like (`python -m ngis.worker`) — on Postgres each job is
claimed with FOR UPDATE SKIP LOCKED, so two workers never take the same job.
Locally the API starts one in a thread (NGIS_INLINE_WORKER=1).
"""
from __future__ import annotations

import logging
import os
import socket
import threading
import time
from datetime import datetime, time as clock, timedelta

from sqlalchemy import select, update

from . import models as m
from . import embeddings, reminders, usage
from .database import init_db, session_scope
from .letters import apply_text, mark, run_retention
from .ocr import OcrUnavailable, RetryableOcrError, get_engine
from .storage import storage

log = logging.getLogger("ngis.worker")
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"
MAX_ATTEMPTS = 5
STALE_AFTER = timedelta(minutes=10)
ILLEGIBLE_BELOW = 0.2


def claim_job() -> int | None:
    with session_scope(unit_ids=None) as db:
        now = m.utcnow()
        # A worker that died mid-job leaves it 'running'; hand it back.
        db.execute(update(m.Job).where(m.Job.state == "running",
                                       m.Job.locked_at < now - STALE_AFTER)
                   .values(state="queued", locked_by=None))
        job_id = db.scalar(select(m.Job.id)
                           .where(m.Job.state == "queued", m.Job.run_after <= now)
                           .order_by(m.Job.id).limit(1)
                           .with_for_update(skip_locked=True))
        if job_id is None:
            return None
        # Conditional update = atomic claim on SQLite too (FOR UPDATE is a no-op there).
        res = db.execute(update(m.Job).where(m.Job.id == job_id, m.Job.state == "queued")
                         .values(state="running", locked_by=WORKER_ID, locked_at=now,
                                 attempts=m.Job.attempts + 1))
        return job_id if res.rowcount == 1 else None


def _finish(job_id: int, *, ok: bool, error: str | None = None, retry: bool = False) -> None:
    with session_scope(unit_ids=None) as db:
        job = db.get(m.Job, job_id)
        if ok:
            job.state, job.error = "done", None
        elif retry and job.attempts < MAX_ATTEMPTS:
            job.state, job.error = "queued", error
            job.run_after = m.utcnow() + timedelta(seconds=30 * 2 ** (job.attempts - 1))
        else:
            job.state, job.error = "failed", error
            letter = db.get(m.Letter, job.letter_id)
            if letter and letter.state in ("queued", "reading"):
                # Never lose the letter: the clerk can still type it in.
                letter.state = "needs_text"
                letter.error = "AI यह फ़ोटो नहीं पढ़ पाया — विभाग चुन लें · AI couldn't read this photo: pick the department"
                mark(db, letter, "letter.updated")
        job.locked_by = None


def next_india_morning():
    """Just after the daily limits reset (midnight in India), as naive UTC."""
    tomorrow = m.ist_date() + timedelta(days=1)
    return datetime.combine(tomorrow, clock(0, 5)) - m.IST


def process_read_letter(job_id: int) -> None:
    with session_scope(unit_ids=None) as db:
        job = db.get(m.Job, job_id)
        letter = db.get(m.Letter, job.letter_id)
        image_key, unit_id = letter.image_key, letter.unit_id
        nothing_to_do = letter.erased_at is not None or not image_key or bool(letter.transcription)
        if not nothing_to_do and letter.state != "ready":   # a case filed by tap stays usable
            letter.state = "reading"
            mark(db, letter, "letter.updated")
    if nothing_to_do:
        _finish(job_id, ok=True)
        return

    try:
        engine = get_engine()
    except OcrUnavailable:
        with session_scope(unit_ids=None) as db:
            letter = db.get(m.Letter, job.letter_id)
            if letter.state != "ready":
                letter.state = "needs_text"
            mark(db, letter, "letter.updated")
        _finish(job_id, ok=True)
        return

    if not usage.take(unit_id, "read"):
        with session_scope(unit_ids=None) as db:
            letter = db.get(m.Letter, job.letter_id)
            if letter.state != "ready":
                letter.state = "needs_text"
            letter.error = "आज की AI सीमा पूरी हो गई — कल यह पत्र अपने आप पढ़ा जाएगा · Today's AI limit is used up; this will be read automatically tomorrow"
            db.add(m.Job(kind="read_letter", letter_id=letter.id, run_after=next_india_morning()))
            mark(db, letter, "letter.updated")
        _finish(job_id, ok=True)
        return

    try:
        with session_scope(unit_ids=None) as db:
            photo = storage.get(db, image_key)
        result = engine.read(photo)
    except RetryableOcrError as e:
        _finish(job_id, ok=False, error=str(e)[:500], retry=True)
        return
    except Exception as e:  # noqa: BLE001 — anything else: retry, then hand to clerk
        log.exception("OCR failed for job %s", job_id)
        _finish(job_id, ok=False, error=f"{type(e).__name__}: {e}"[:500], retry=True)
        return

    with session_scope(unit_ids=None) as db:
        letter = db.get(m.Letter, job.letter_id)
        if letter.erased_at or letter.transcription:
            pass   # erased, or a person typed it while we were reading
        elif result.legibility < ILLEGIBLE_BELOW or not result.transcription.strip():
            if letter.state != "ready":
                letter.state = "needs_text"
            letter.error = "फ़ोटो साफ़ नहीं है — दोबारा लें, या विभाग चुनें · The photo is hard to read: retake it, or pick the department"
            letter.ocr_confidence = result.legibility
        else:
            apply_text(db, letter, result.transcription, result)
        mark(db, letter, "letter.updated")
    _finish(job_id, ok=True)


HANDLERS = {"read_letter": process_read_letter}


def run_once() -> bool:
    """Process one job. Returns False when the queue is empty."""
    job_id = claim_job()
    if job_id is None:
        return False
    with session_scope(unit_ids=None) as db:
        kind = db.get(m.Job, job_id).kind
    HANDLERS[kind](job_id)
    return True


def run_forever(stop: threading.Event | None = None, idle_sleep: float = 1.0) -> None:
    stop = stop or threading.Event()
    last_retention = last_index = 0.0
    log.info("worker %s started", WORKER_ID)
    while not stop.is_set():
        try:
            if time.monotonic() - last_retention > 3600:
                with session_scope(unit_ids=None) as db:
                    n = run_retention(db)
                if n:
                    log.info("retention: erased personal data from %d letters", n)
                reminders.prepare()
                last_retention = time.monotonic()
            if not run_once():
                if time.monotonic() - last_index > 60:
                    embeddings.index_pending()
                    last_index = time.monotonic()
                stop.wait(idle_sleep)
        except Exception:  # keep the loop alive no matter what
            log.exception("worker loop error")
            stop.wait(5)


def start_in_thread() -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=run_forever, args=(stop,), daemon=True, name="ngis-worker").start()
    return stop


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    init_db()
    run_forever()
