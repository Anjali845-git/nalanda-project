"""Letter photos.

Every upload is decoded and re-encoded, which (1) rejects anything that is not
a real image and (2) drops EXIF metadata — phone photos carry GPS location,
which we have no reason to keep.

LocalStorage writes to disk. For many offices swap in an S3-compatible store
(Supabase Storage, AWS Mumbai) behind the same two methods.
"""
from __future__ import annotations

import io
import uuid
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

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


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root

    def put(self, unit_id: int, data: bytes) -> str:
        key = f"{unit_id}/{datetime.now(timezone.utc):%Y/%m}/{uuid.uuid4().hex}.jpg"
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def get(self, key: str) -> bytes:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise FileNotFoundError(key)  # no ../ escapes
        return path.read_bytes()

    def delete(self, key: str) -> None:
        try:
            (self.root / key).unlink()
        except FileNotFoundError:
            pass


storage = LocalStorage(settings.media_dir)
