"""What a hosted copy relies on: first start, photos in the database, and the
login brake when the visitor's address can't be trusted."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from ngis import models as m
from ngis import seed
from ngis.config import settings
from ngis.database import Base, engine, init_db, session_scope
from ngis.main import app
from ngis.storage import DbStorage

from .conftest import jpeg_bytes, login


def test_first_start_fills_an_empty_database_once():
    Base.metadata.drop_all(engine)
    init_db()
    seed.first_start("first-password-123")
    seed.first_start("another-password-456")          # later change: no effect on existing logins
    try_login = lambda pw: TestClient(app).post("/api/auth/login", json={"username": "sdo.hilsa", "password": pw})  # noqa: E731
    assert try_login("first-password-123").status_code == 200
    assert try_login("another-password-456").status_code == 401
    with session_scope() as db:
        assert len(db.scalars(select(m.Letter)).all()) == len(seed.PRACTICE)


def test_first_start_refuses_a_weak_password():
    with pytest.raises(RuntimeError):
        seed.first_start("short")


def test_changing_address_does_not_dodge_the_limit_for_one_username():
    object.__setattr__(settings, "client_ip_header", "cf-connecting-ip")
    try:
        codes = [TestClient(app).post("/api/auth/login", json={"username": "SDO.hilsa", "password": "nope"},
                                      headers={"CF-Connecting-IP": f"10.0.0.{i}"}).status_code for i in range(11)]
    finally:
        object.__setattr__(settings, "client_ip_header", "")
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_photos_can_live_in_the_database():
    store = DbStorage()
    with session_scope() as db:
        unit = db.scalar(select(m.Unit.id).where(m.Unit.code == "HLS"))
        key = store.put(db, unit, jpeg_bytes())
    with session_scope() as db:
        assert store.get(db, key) == jpeg_bytes()
        store.delete(db, key)
    with session_scope() as db, pytest.raises(FileNotFoundError):
        store.get(db, key)


def test_phone_is_told_saved_only_after_the_database_saved(monkeypatch):
    """The phone deletes its copy on success, so a failed save must never
    look like one."""
    from sqlalchemy.orm import Session

    from .test_api import link_phone
    linked = link_phone(login("clerk.hilsa"))
    phone = TestClient(app, raise_server_exceptions=False, headers=linked.headers)

    def broken(self):
        raise RuntimeError("database went away")
    monkeypatch.setattr(Session, "commit", broken)
    r = phone.post("/api/capture", files={"file": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 500


def test_every_route_commits_before_replying():
    from pathlib import Path

    import ngis
    for f in Path(ngis.__file__).parent.rglob("*.py"):
        assert "Depends(get_db)" not in f.read_text(), f"{f.name}: use Depends(get_db, scope=\"function\")"
