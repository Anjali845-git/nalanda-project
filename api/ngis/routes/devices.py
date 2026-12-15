"""Linking a phone, once.

  desktop  POST /api/devices/pair          → one-time code, shown as a QR
  phone    POST /api/devices/claim {code}  → long-lived *upload-only* token

The code travels in the URL #fragment, which browsers never send to the
server, so it doesn't end up in any access log.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import models as m
from ..config import settings
from ..database import apply_tenant_scope
from ..deps import Principal, audit, current_device, current_principal, ensure_visible, get_db
from ..security import digest, new_secret

router = APIRouter(prefix="/api/devices", tags=["devices"])


class PairIn(BaseModel):
    office_id: int | None = None


class ClaimIn(BaseModel):
    code: str = Field(min_length=10, max_length=100)
    label: str = Field(default="Phone", max_length=80)


@router.post("/pair")
def start_pairing(body: PairIn, p: Principal = Depends(current_principal),
                  db: Session = Depends(get_db, scope="function")):
    office_id = body.office_id or p.user.unit_id
    ensure_visible(p, office_id)
    # 128 bits is ample for a single-use code that dies in 15 minutes, and a
    # shorter URL makes a less dense QR that cheap phone cameras read easily.
    code = new_secret(16)
    expires = m.utcnow() + timedelta(minutes=settings.pairing_minutes)
    db.add(m.Pairing(unit_id=office_id, created_by=p.user.id, code_hash=digest(code),
                     expires_at=expires))
    audit(db, "device.pairing_started", unit_id=office_id, user_id=p.user.id)
    return {"code": code, "expires_at": expires, "path": f"/c/#pair={code}"}


@router.post("/claim")
def claim(body: ClaimIn, db: Session = Depends(get_db, scope="function")):
    pairing = db.scalar(select(m.Pairing).where(m.Pairing.code_hash == digest(body.code)))
    if not pairing or pairing.used_at or pairing.expires_at < m.utcnow():
        raise HTTPException(400, "This QR has expired. Ask for a new one on the computer.")
    apply_tenant_scope(db, [pairing.unit_id])  # Postgres RLS: now we know the office
    # Conditional update: if two phones scan the same QR at once, only one wins.
    won = db.execute(update(m.Pairing).where(m.Pairing.id == pairing.id, m.Pairing.used_at.is_(None))
                     .values(used_at=m.utcnow())).rowcount
    if won != 1:
        raise HTTPException(400, "This QR was already used. Ask for a new one on the computer.")
    token = new_secret()
    dev = m.Device(unit_id=pairing.unit_id, user_id=pairing.created_by,
                   label=body.label.strip() or "Phone", token_hash=digest(token))
    db.add(dev)
    db.flush()
    unit = db.get(m.Unit, pairing.unit_id)
    audit(db, "device.linked", unit_id=pairing.unit_id, user_id=pairing.created_by,
          device_id=dev.id, target=dev.label)
    db.add(m.Event(unit_id=pairing.unit_id, kind="device.linked"))
    return {"token": token, "device_id": dev.id,
            "office": {"name": unit.name, "name_hi": unit.name_hi, "code": unit.code}}


@router.get("/whoami")
def device_whoami(dev: m.Device = Depends(current_device), db: Session = Depends(get_db, scope="function")):
    unit = db.get(m.Unit, dev.unit_id)
    return {"device_id": dev.id, "label": dev.label,
            "office": {"name": unit.name, "name_hi": unit.name_hi, "code": unit.code}}


@router.get("")
def list_devices(p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    rows = db.scalars(select(m.Device).where(m.Device.unit_id.in_(p.unit_ids),
                                             m.Device.revoked_at.is_(None))
                      .order_by(m.Device.created_at.desc()))
    return [{"id": d.id, "label": d.label, "owner": d.user.name, "office_id": d.unit_id,
             "created_at": d.created_at, "last_seen_at": d.last_seen_at} for d in rows]


@router.post("/{device_id}/revoke")
def revoke(device_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    dev = db.get(m.Device, device_id)
    if not dev:
        raise HTTPException(404, "Not found")
    ensure_visible(p, dev.unit_id)
    if p.role == "clerk" and dev.user_id != p.user.id:
        raise HTTPException(403, "You can remove only your own phone")
    dev.revoked_at = m.utcnow()
    audit(db, "device.revoked", unit_id=dev.unit_id, user_id=p.user.id, device_id=dev.id)
    return {"ok": True}
