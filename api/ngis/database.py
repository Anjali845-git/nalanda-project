"""Engine + session factory. One code path for SQLite (dev) and Postgres (prod).

Tenant isolation is enforced twice:
  1. Every query in the routers goes through `tenancy.visible_unit_ids`.
  2. On Postgres, `ngis.unit_ids` is set per transaction and the row-level
     security policies in `sql/rls.sql` refuse rows outside it — so a router
     that forgets its filter still cannot leak another office's letters.
"""
from __future__ import annotations

import re
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from .config import API_DIR, settings


SETUP_LOCK = 618033   # any fixed number: one server process sets up at a time


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    if url.startswith("sqlite"):
        path = url.split("sqlite:///", 1)[-1]
        if path and path != ":memory:":
            from pathlib import Path
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(eng, "connect")
        def _pragmas(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")      # readers never block the writer
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=30000")
            cur.close()
        return eng
    # Newer SQLAlchemy reads a bare postgresql:// as psycopg 3; we ship psycopg2.
    scheme, rest = url.split("://", 1)
    if scheme in ("postgres", "postgresql"):
        url = f"postgresql+psycopg2://{rest}"
    # Supabase transaction pooler (6543) already pools; don't double-pool.
    if ":6543/" in url:
        if settings.db_role:
            raise ValueError("NGIS_DB_ROLE needs the session pooler (port 5432), not port 6543")
        return create_engine(url, poolclass=NullPool)
    eng = create_engine(url, pool_pre_ping=True, pool_size=settings.db_pool, max_overflow=settings.db_pool)
    if settings.db_role:
        _work_as_role(eng, url, _identifier(settings.db_role))
    return eng


def _identifier(name: str) -> str:
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", name):
        raise ValueError("NGIS_DB_ROLE must be a simple lower-case name")
    return name


def _work_as_role(eng, url: str, role: str) -> None:
    """Create the role and its private schema once, then switch every
    connection to it. Not `public`: Supabase publishes that schema as an API."""
    def setup(cur):
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (SETUP_LOCK,))
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
        if not cur.fetchone():
            cur.execute(f"CREATE ROLE {role} NOLOGIN")
            cur.execute(f"GRANT {role} TO CURRENT_USER")
        cur.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", (role,))
        if not cur.fetchone():
            cur.execute(f"CREATE SCHEMA {role} AUTHORIZATION {role}")

    done = False

    @event.listens_for(eng, "connect", insert=True)
    def _switch(dbapi_conn, _):
        nonlocal done
        with dbapi_conn.cursor() as cur:
            if not done:
                setup(cur)
                dbapi_conn.commit()
                done = True
            cur.execute(f"SET ROLE {role}")
            cur.execute(f"SET search_path = {role}")
        dbapi_conn.commit()   # otherwise the pool's rollback would undo it


engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def is_postgres() -> bool:
    return engine.dialect.name == "postgresql"


def apply_tenant_scope(db: Session, unit_ids: list[int] | None) -> None:
    """Postgres only: tell the RLS policies which offices this transaction may
    touch. `None` = the background worker, which serves every office."""
    if not is_postgres():
        return
    if unit_ids is None:
        db.execute(text("SELECT set_config('ngis.worker', 'on', true)"))
    else:
        db.execute(text("SELECT set_config('ngis.unit_ids', :ids, true)"),
                   {"ids": ",".join(str(i) for i in unit_ids) or "0"})


@contextmanager
def session_scope(unit_ids: list[int] | None = None):
    db = SessionLocal()
    try:
        apply_tenant_scope(db, unit_ids)
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    from . import models  # noqa: F401  (register tables)
    if not is_postgres():
        Base.metadata.create_all(engine)
        return
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SETUP_LOCK})
        if conn.scalar(text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")):
            raise RuntimeError("This database user ignores row-level security, so offices would not be "
                               "separated. Set NGIS_DB_ROLE=ngis_app, or connect as a plain role.")
        Base.metadata.create_all(conn)
        conn.connection.cursor().execute((API_DIR / "sql" / "rls.sql").read_text())
