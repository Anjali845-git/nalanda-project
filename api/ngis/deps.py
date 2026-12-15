"""Request-scoped helpers: who is calling, which offices they may see, and the
small write helpers (audit, events) every router uses."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .config import settings
from .database import SessionLocal, apply_tenant_scope
from .security import digest, read_session_token

SESSION_COOKIE = "ngis_session"


@dataclass
class Principal:
    user: m.User
    unit_ids: list[int]          # every office this user may see

    @property
    def role(self) -> str:
        return self.user.role


def descendant_unit_ids(db: Session, root_id: int) -> list[int]:
    """root + every office below it. Hierarchy is shallow (≤4 levels), so a
    loop of IN-queries is cheaper and more portable than a recursive CTE."""
    ids, frontier = [root_id], [root_id]
    while frontier:
        frontier = list(db.scalars(select(m.Unit.id).where(m.Unit.parent_id.in_(frontier))))
        ids.extend(frontier)
    return ids


def get_db() -> Iterator[Session]:
    """Always use as Depends(get_db, scope="function"): the commit then happens
    BEFORE the reply is sent. FastAPI's default is after, which tells a phone
    "saved" (and it deletes its copy) while the save can still fail."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def current_principal(db: Session = Depends(get_db, scope="function"),
                      ngis_session: str | None = Cookie(default=None)) -> Principal:
    uid = read_session_token(ngis_session) if ngis_session else None
    user = db.get(m.User, uid) if uid else None
    if not user or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please log in")
    # Admins see their whole subtree; SDOs and clerks only their own office.
    unit_ids = descendant_unit_ids(db, user.unit_id) if user.role == "admin" else [user.unit_id]
    apply_tenant_scope(db, unit_ids)
    return Principal(user=user, unit_ids=unit_ids)


def require_role(*roles: str):
    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if p.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed for your role")
        return p
    return dep


def current_device(db: Session = Depends(get_db, scope="function"),
                   authorization: str | None = Header(default=None)) -> m.Device:
    token = (authorization or "").removeprefix("Bearer ").strip()
    dev = db.scalar(select(m.Device).where(m.Device.token_hash == digest(token))) if token else None
    if not dev or dev.revoked_at is not None or not dev.user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Phone not linked — scan the QR again")
    apply_tenant_scope(db, [dev.unit_id])
    dev.last_seen_at = m.utcnow()
    return dev


def ensure_visible(p: Principal, unit_id: int) -> None:
    if unit_id not in p.unit_ids:
        # 404, not 403: don't confirm that another office's record exists.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")


def audit(db: Session, action: str, *, unit_id: int | None, user_id: int | None = None,
          device_id: int | None = None, target: str | None = None,
          detail: dict | None = None) -> None:
    db.add(m.AuditLog(unit_id=unit_id, user_id=user_id, device_id=device_id,
                      action=action, target=target, detail=detail))


def emit(db: Session, unit_id: int, kind: str, letter_id: int | None = None) -> None:
    db.add(m.Event(unit_id=unit_id, kind=kind, letter_id=letter_id))


def client_ip(request: Request) -> str:
    if settings.client_ip_header and (ip := request.headers.get(settings.client_ip_header)):
        return ip.strip()[:64]
    # The last hop is the one our own proxy wrote; earlier ones are client-supplied.
    fwd = request.headers.get("x-forwarded-for") if settings.trust_proxy else None
    return fwd.split(",")[-1].strip() if fwd else (request.client.host if request.client else "?")
