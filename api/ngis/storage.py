"""Letter photos.

Every upload is decoded and re-encoded, which (1) rejects anything that is not
a real image and (2) drops EXIF metadata — phone photos carry GPS location,
which we have no reason to keep.

LocalStorage writes to disk, DbStorage to the database. For many offices swap
in an S3-compatible store (AWS Mumbai) behind the same three methods.
"""
from __future__ import annotations

import io
import uuid
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import delete
from sqlalchemy.orm import Session

from . import models as m
from .config import settings

MAX_SIDE = 2000  # px — plenty for handwriting OCR, keeps files ~300-600 KB

try:  # iPhone photos
    from pillow_heif import register_heif_opener
    register_heif_opener()
except Exception:  # optional dependency
    pass


class BadImage(ValueError):
    pass


def normalise_image(raw: bytes) -> bytes:
    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)  # honour rotation, then drop EXIF
        img = img.convert("RGB")
    except (UnidentifiedImageError, OSError) as e:
        raise BadImage("Not a readable photo") from e
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85, optimize=True)  # no exif= → stripped
    return out.getvalue()


def _new_key(unit_id: int) -> str:
    return f"{unit_id}/{datetime.now(timezone.utc):%Y/%m}/{uuid.uuid4().hex}.jpg"


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root

    def put(self, db: Session, unit_id: int, data: bytes) -> str:
        key = _new_key(unit_id)
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def get(self, db: Session, key: str) -> bytes:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise FileNotFoundError(key)  # no ../ escapes
        return path.read_bytes()

    def delete(self, db: Session, key: str) -> None:
        try:
            (self.root / key).unlink()
        except FileNotFoundError:
            pass


class DbStorage:
    """Photos inside the database: saved and erased in the same transaction as
    the letter, and behind the same row-level security."""

    def put(self, db: Session, unit_id: int, data: bytes) -> str:
        key = _new_key(unit_id)
        db.add(m.Photo(key=key, unit_id=unit_id, data=data))
        return key

    def get(self, db: Session, key: str) -> bytes:
        photo = db.get(m.Photo, key)
        if not photo:
            raise FileNotFoundError(key)
        return photo.data

    def delete(self, db: Session, key: str) -> None:
        db.execute(delete(m.Photo).where(m.Photo.key == key))


storage = DbStorage() if settings.media_store == "db" else LocalStorage(settings.media_dir)
