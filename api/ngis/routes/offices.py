"""Offices and people. A district admin adds SDO offices and their SDOs; an
SDO adds and removes their own clerks."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..deps import Principal, audit, current_principal, ensure_visible, get_db, require_role
from ..security import hash_password

router = APIRouter(prefix="/api", tags=["offices"])


class OfficeIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    name_hi: str | None = None
    code: str = Field(min_length=2, max_length=8)
    parent_id: int | None = None


class UserIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    role: str
    phone: str | None = None
    office_id: int | None = None


def _user_out(u: m.User) -> dict:
    return {"id": u.id, "name": u.name, "username": u.username, "role": u.role,
            "phone": u.phone, "active": u.active, "office_id": u.unit_id,
            "last_login_at": u.last_login_at}


@router.get("/offices")
def list_offices(p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    rows = db.scalars(select(m.Unit).where(m.Unit.id.in_(p.unit_ids)).order_by(m.Unit.name))
    return [{"id": u.id, "name": u.name, "name_hi": u.name_hi, "kind": u.kind,
             "code": u.code, "parent_id": u.parent_id} for u in rows]


@router.post("/offices", status_code=201)
def create_office(body: OfficeIn, p: Principal = Depends(require_role("admin")),
                  db: Session = Depends(get_db, scope="function")):
    parent_id = body.parent_id or p.user.unit_id
    ensure_visible(p, parent_id)
    code = body.code.strip().upper()
    if not re.fullmatch(r"[A-Z]{2,8}", code):
        raise HTTPException(422, "Code must be 2–8 letters, e.g. HLS")
    if db.scalar(select(m.Unit).where(m.Unit.code == code)):
        raise HTTPException(409, "That office code is already used")
    unit = m.Unit(kind="subdivision", name=body.name.strip(), name_hi=body.name_hi,
                  code=code, parent_id=parent_id)
    db.add(unit)
    db.flush()
    audit(db, "office.created", unit_id=unit.id, user_id=p.user.id, target=code)
    return {"id": unit.id, "code": code}


@router.get("/users")
def list_users(p: Principal = Depends(require_role("admin", "sdo")), db: Session = Depends(get_db, scope="function")):
    rows = db.scalars(select(m.User).where(m.User.unit_id.in_(p.unit_ids)).order_by(m.User.role, m.User.name))
    return [_user_out(u) for u in rows]


@router.post("/users", status_code=201)
def create_user(body: UserIn, p: Principal = Depends(require_role("admin", "sdo")),
                db: Session = Depends(get_db, scope="function")):
    office_id = body.office_id or p.user.unit_id
    ensure_visible(p, office_id)
    # SDOs may only add clerks to their own office; admins may add SDOs/clerks.
    allowed = {"sdo": {"clerk"}, "admin": {"sdo", "clerk", "admin"}}[p.role]
    if body.role not in allowed:
        raise HTTPException(403, f"You can add: {', '.join(sorted(allowed))}")
    uname = body.username.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,64}", uname):
        raise HTTPException(422, "Username: letters, numbers, . _ - only")
    if db.scalar(select(m.User).where(func.lower(m.User.username) == uname)):
        raise HTTPException(409, "That username is taken")
    u = m.User(unit_id=office_id, role=body.role, name=body.name.strip(), username=uname,
               phone=body.phone, password_hash=hash_password(body.password))
    db.add(u)
    db.flush()
    audit(db, "user.created", unit_id=office_id, user_id=p.user.id, target=uname,
          detail={"role": body.role})
    return _user_out(u)


@router.post("/users/{user_id}/deactivate")
def deactivate_user(user_id: int, p: Principal = Depends(require_role("admin", "sdo")),
                    db: Session = Depends(get_db, scope="function")):
    u = db.get(m.User, user_id)
    if not u:
        raise HTTPException(404, "Not found")
    ensure_visible(p, u.unit_id)
    if u.id == p.user.id:
        raise HTTPException(400, "You can't remove yourself")
    if p.role == "sdo" and u.role != "clerk":
        raise HTTPException(403, "SDOs can remove clerks only")
    u.active = False
    # Their linked phones stop working immediately too.
    for d in db.scalars(select(m.Device).where(m.Device.user_id == u.id, m.Device.revoked_at.is_(None))):
        d.revoked_at = m.utcnow()
    audit(db, "user.deactivated", unit_id=u.unit_id, user_id=p.user.id, target=u.username)
    return {"ok": True}
