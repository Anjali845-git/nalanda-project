"""Engine + session factory. One code path for SQLite (dev) and Postgres (prod).

Tenant isolation is enforced twice:
  1. Every query in the routers goes through `tenancy.visible_unit_ids`.
  2. On Postgres, `ngis.unit_ids` is set per transaction and the row-level
     security policies in `sql/rls.sql` refuse rows outside it — so a router
     that forgets its filter still cannot leak another office's letters.
"""
from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from .config import settings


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
        return create_engine(url, poolclass=NullPool)
    return create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=20)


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
    Base.metadata.create_all(engine)
