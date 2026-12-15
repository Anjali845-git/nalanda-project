"""Login / logout / who am I. Sessions live in an httpOnly cookie, so page
scripts can never read the token."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..config import settings
from ..deps import SESSION_COOKIE, Principal, audit, client_ip, current_principal, get_db
from ..security import make_session_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Simple brake on password guessing: 10 tries / 5 min per address AND per
# username, so changing (or faking) the address doesn't help. Per process —
# put a shared limiter (e.g. at the proxy) in front when running many servers.
_attempts: dict[str, deque] = defaultdict(deque)
_WINDOW, _MAX = 300, 10


def _rate_limit(key: str) -> None:
    q, now = _attempts[key], time.monotonic()
    while q and now - q[0] > _WINDOW:
        q.popleft()
    if len(q) >= _MAX:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many attempts. Please wait 5 minutes.")
    q.append(now)


class LoginIn(BaseModel):
    username: str
    password: str


def me_payload(p: Principal, db: Session) -> dict:
    u, unit = p.user, p.user.unit
    return {"id": u.id, "name": u.name, "role": u.role, "username": u.username,
            "office": {"id": unit.id, "name": unit.name, "name_hi": unit.name_hi,
                       "kind": unit.kind, "code": unit.code},
            "office_ids": p.unit_ids}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db, scope="function")):
    ip = client_ip(request)
    who = "user:" + body.username.strip().lower()[:64]
    _rate_limit(ip)
    _rate_limit(who)
    user = db.scalar(select(m.User).where(func.lower(m.User.username) == body.username.strip().lower()))
    if not verify_password(body.password, user.password_hash if user else None) or not user.active:
        audit(db, "auth.login_failed", unit_id=user.unit_id if user else None,
              detail={"ip": ip})
        db.commit()  # the exception below rolls back; the failed attempt must stay logged
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password")
    user.last_login_at = m.utcnow()
    audit(db, "auth.login", unit_id=user.unit_id, user_id=user.id, detail={"ip": ip})
    response.set_cookie(SESSION_COOKIE, make_session_token(user.id), httponly=True,
                        samesite="lax", secure=settings.secure_cookies,
                        max_age=settings.session_hours * 3600, path="/")
    _attempts.pop(ip, None)
    _attempts.pop(who, None)
    return {"ok": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    return me_payload(p, db)
