import io
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="ngis-test-")
os.environ.update({
    # SQLite by default. Set NGIS_TEST_DATABASE_URL to a throwaway Postgres
    # database (non-superuser role) to run everything with RLS switched on.
    "NGIS_DATABASE_URL": os.environ.get("NGIS_TEST_DATABASE_URL", f"sqlite:///{_tmp}/test.db"),
    "NGIS_MEDIA_DIR": f"{_tmp}/media",
    "NGIS_INLINE_WORKER": "0",
    "NGIS_JWT_SECRET": "test-secret-not-for-production-0123456789",
    "NGIS_WEB_DIST": f"{_tmp}/no-web",
    "GEMINI_API_KEY": "",
})

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from ngis import models as m  # noqa: E402
from ngis import drafts, embeddings, ocr, translate  # noqa: E402
from ngis.database import Base, engine, is_postgres, session_scope  # noqa: E402
from ngis.main import app  # noqa: E402
from ngis.routes import auth as auth_routes  # noqa: E402
from ngis.security import hash_password  # noqa: E402

PASSWORD = "correct-horse-1"
RLS_SQL = (Path(__file__).parent.parent / "sql" / "rls.sql").read_text()


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    if is_postgres():
        with engine.begin() as conn:
            conn.connection.cursor().execute(RLS_SQL)  # raw: the file contains %I
    auth_routes._attempts.clear()
    ocr.set_engine(None)
    translate.set_translator(None)
    drafts.set_writer(None)
    embeddings.set_embedder(None)
    with session_scope() as db:
        nld = m.Unit(code="NLD", kind="district", name="Nalanda")
        db.add(nld); db.flush()
        hls = m.Unit(code="HLS", kind="subdivision", name="Hilsa", parent_id=nld.id)
        rjg = m.Unit(code="RJG", kind="subdivision", name="Rajgir", parent_id=nld.id)
        db.add_all([hls, rjg]); db.flush()
        h = hash_password(PASSWORD)
        db.add_all([
            m.User(username="admin", role="admin", name="Admin", unit_id=nld.id, password_hash=h),
            m.User(username="sdo.hilsa", role="sdo", name="SDO H", unit_id=hls.id, password_hash=h),
            m.User(username="clerk.hilsa", role="clerk", name="Clerk H", unit_id=hls.id, password_hash=h),
            m.User(username="sdo.rajgir", role="sdo", name="SDO R", unit_id=rjg.id, password_hash=h),
        ])
    yield


def login(username: str) -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def client_for():
    return login


def jpeg_bytes(color=(240, 230, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), color).save(buf, format="JPEG")
    return buf.getvalue()


class FakeOcr:
    def __init__(self, text="ग्राम: बेलदारी, हिलसा में हैंडपंप खराब है, पानी नहीं आ रहा। मेरा नाम रामेश्वर प्रसाद",
                 legibility=0.9, fail_with=None):
        self.text, self.legibility, self.fail_with, self.calls = text, legibility, fail_with, 0

    def read(self, jpeg):
        self.calls += 1
        if self.fail_with:
            raise self.fail_with
        return ocr.OcrResult(transcription=self.text, complainant_name="रामेश्वर प्रसाद",
                             complainant_phone="9876543210", village="बेलदारी", block=None,
                             letter_date="02/12/2026", summary_en="Broken handpump, no water.",
                             legibility=self.legibility)
