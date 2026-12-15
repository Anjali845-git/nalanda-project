"""Load test: a real server, a big database and many offices at once.

    python loadtest.py                                   (SQLite, 100k letters)
    python loadtest.py --db postgresql://role@host/db    (an EMPTY throwaway database)

Uses made-up letters only. Refuses a database that already has offices in it.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import random
import socket
import subprocess
import sys
import tempfile
import time
from datetime import timedelta
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--db")
ap.add_argument("--letters", type=int, default=100_000)
ap.add_argument("--offices", type=int, default=100)
ap.add_argument("--users", type=int, default=50, help="people clicking at the same time")
ap.add_argument("--seconds", type=int, default=20)
ap.add_argument("--workers", type=int, default=1, help="server processes")
args = ap.parse_args()

tmp = tempfile.mkdtemp(prefix="ngis-load-")
os.environ.update(NGIS_DATABASE_URL=args.db or f"sqlite:///{tmp}/load.db", NGIS_MEDIA_DIR=f"{tmp}/media",
                  NGIS_INLINE_WORKER="0", NGIS_JWT_SECRET="load-test-only-0123456789-0123456789", GEMINI_API_KEY="")

import httpx  # noqa: E402
from sqlalchemy import func, insert, select  # noqa: E402

from ngis import models as m  # noqa: E402
from ngis.database import engine, init_db, is_postgres, session_scope  # noqa: E402
from ngis.security import make_session_token  # noqa: E402
from ngis.sorting import CATEGORIES  # noqa: E402

PROBLEMS = ["हैंडपंप खराब है, पानी नहीं आ रहा", "ट्रांसफार्मर जल गया, बिजली नहीं है", "सड़क में गड्ढे हैं",
            "राशन नहीं मिल रहा", "पेंशन चार महीने से बंद है", "जमीन पर कब्जा हो गया है"]
VILLAGES = ["बेलदारी", "कोरमा", "तेलमर", "चंडी", "परबलपुर", "इस्लामपुर"]


def fill() -> list[tuple[int, int]]:
    init_db()
    rnd = random.Random(7)
    now = m.utcnow()
    with session_scope() as db:
        if db.scalar(select(func.count()).select_from(m.Unit)):
            sys.exit("This database is not empty. Use a throwaway one.")
        units = [m.Unit(code=f"L{i:04d}", kind="subdivision", name=f"Load {i}") for i in range(args.offices)]
        db.add_all(units)
        db.flush()
        users = [m.User(username=f"load{i}", role="sdo", name=f"Load {i}", unit_id=u.id, password_hash="x")
                 for i, u in enumerate(units)]
        db.add_all(users)
        db.flush()
        people = [(u.id, u.unit_id) for u in users]
        for start in range(0, args.letters, 5000):
            rows = []
            for i in range(start, min(start + 5000, args.letters)):
                got = now - timedelta(days=rnd.randint(0, 365))
                done = rnd.random() < 0.8
                village = rnd.choice(VILLAGES)
                rows.append(dict(unit_id=units[i % args.offices].id, case_no=f"LOAD-{i:07d}", state="ready",
                                 source="typed", transcription=f"ग्राम: {village} में {rnd.choice(PROBLEMS)} ({i})",
                                 village=village, category=rnd.choice(list(CATEGORIES)), received_at=got,
                                 captured_at=got, status="Resolved" if done else "Open",
                                 resolved_at=got if done else None,
                                 due_on=(got + timedelta(days=rnd.randint(3, 30))).date()))
            db.execute(insert(m.Letter), rows)
    if is_postgres():
        with engine.begin() as conn:
            conn.connection.cursor().execute((Path(__file__).parent / "sql" / "rls.sql").read_text())
            conn.connection.cursor().execute("ANALYZE")
    return people


async def person(client: httpx.AsyncClient, user: tuple[int, int], stop: float, out: dict, rnd: random.Random):
    client.cookies.set("ngis_session", make_session_token(user[0]))
    ids: list[int] = []
    await asyncio.sleep(rnd.uniform(0, 5))   # an office doesn't arrive all at once
    while time.monotonic() < stop:
        case = f"/api/letters/{rnd.choice(ids)}" if ids else "/api/summary"
        name, req = rnd.choice([
            ("home: counts", ("GET", "/api/summary")),
            ("home: work list", ("GET", "/api/letters?view=today")),
            ("open a case", ("GET", case)),
            ("same-problem check", ("GET", case + "/related" if ids else case)),
            ("exact search", ("GET", "/api/letters?view=all&q=बेलदारी")),
            ("search by meaning", ("GET", "/api/search?q=broken handpump")),
            ("add a typed letter", ("POST", "/api/letters/typed")),
        ])
        t = time.perf_counter()
        try:
            r = await client.request(*req, json={"text": f"ग्राम: कोरमा में {rnd.choice(PROBLEMS)}"}
                                     if req[0] == "POST" else None)
            ok = r.status_code < 400
        except httpx.HTTPError:
            ok = False
        out.setdefault(name, []).append((time.perf_counter() - t, ok))
        if ok and name == "home: work list":
            rows = r.json()
            if any(x["office_id"] != user[1] for x in rows):
                out["LEAK"] = True
            ids = [x["id"] for x in rows]
        await asyncio.sleep(rnd.uniform(0.2, 1.0))   # people read before they click again


async def drive(base: str, people) -> dict:
    out: dict = {}
    stop = time.monotonic() + args.seconds
    clients = [httpx.AsyncClient(base_url=base, timeout=30) for _ in range(args.users)]
    await asyncio.gather(*(person(c, people[i % len(people)], stop, out, random.Random(i))
                           for i, c in enumerate(clients)))
    for c in clients:
        await c.aclose()
    return out


def main() -> None:
    t = time.time()
    people = fill()
    print(f"{args.letters:,} letters in {args.offices} offices on {engine.dialect.name} "
          f"(filled in {time.time() - t:.0f}s)")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "ngis.main:app", "--port", str(port),
                            "--workers", str(args.workers), "--log-level", "warning"],
                           cwd=Path(__file__).parent)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(60):
            try:
                httpx.get(base + "/api/health")
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        out = asyncio.run(drive(base, people))
    finally:
        srv.terminate()
        srv.wait(10)
    leak = out.pop("LEAK", False)
    print(f"\n{args.users} people for {args.seconds}s, {args.workers} server process(es)\n")
    print(f"{'action':22}{'count':>7}{'p50 ms':>9}{'p95 ms':>9}{'errors':>8}")
    for name, xs in sorted(out.items()):
        ms = sorted(x * 1000 for x, _ in xs)
        print(f"{name:22}{len(ms):>7}{ms[len(ms) // 2]:>9.0f}{ms[min(len(ms) - 1, int(len(ms) * .95))]:>9.0f}"
              f"{sum(not ok for _, ok in xs):>8}")
    print("\nAnother office's letter seen:", "YES — BUG" if leak else "never")
    sys.exit(1 if leak or any(not ok for xs in out.values() for _, ok in xs) else 0)


if __name__ == "__main__":
    main()
