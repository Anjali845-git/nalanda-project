import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient

from ngis import models as m
from ngis import ocr, worker
from ngis.database import session_scope
from ngis.letters import run_retention
from ngis.main import app
from ngis.pii import mask

from .conftest import PASSWORD, FakeOcr, jpeg_bytes, login


def link_phone(c: TestClient) -> TestClient:
    code = c.post("/api/devices/pair", json={}).json()["code"]
    phone = TestClient(app)
    tok = phone.post("/api/devices/claim", json={"code": code, "label": "Clerk phone"}).json()["token"]
    phone.headers["Authorization"] = f"Bearer {tok}"
    return phone


def send_photo(phone: TestClient, cid: str | None = None):
    return phone.post("/api/capture", files={"file": ("a.jpg", jpeg_bytes(), "image/jpeg")},
                      data={"client_uuid": cid or str(uuid.uuid4())})


def drain():
    while worker.run_once():
        pass


# ---------------------------------------------------------------- logins
def test_login_and_me():
    c = login("clerk.hilsa")
    me = c.get("/api/auth/me").json()
    assert me["role"] == "clerk" and me["office"]["code"] == "HLS"


def test_wrong_password_rejected_and_rate_limited():
    c = TestClient(app)
    for _ in range(10):
        assert c.post("/api/auth/login", json={"username": "sdo.hilsa", "password": "nope"}).status_code == 401
    r = c.post("/api/auth/login", json={"username": "sdo.hilsa", "password": PASSWORD})
    assert r.status_code == 429


def test_no_session_is_401():
    assert TestClient(app).get("/api/letters").status_code == 401


# ---------------------------------------------------------------- roles
def test_sdo_can_add_clerk_but_not_sdo():
    c = login("sdo.hilsa")
    body = {"name": "New Clerk", "username": "clerk2.hilsa", "password": "longenough1", "role": "clerk"}
    assert c.post("/api/users", json=body).status_code == 201
    body.update(username="sdo2", role="sdo")
    assert c.post("/api/users", json=body).status_code == 403


def test_clerk_cannot_manage_users():
    assert login("clerk.hilsa").get("/api/users").status_code == 403


def test_deactivated_user_and_their_phone_are_locked_out():
    sdo = login("sdo.hilsa")
    clerk = login("clerk.hilsa")
    phone = link_phone(clerk)
    clerk_id = clerk.get("/api/auth/me").json()["id"]
    assert sdo.post(f"/api/users/{clerk_id}/deactivate").status_code == 200
    assert clerk.get("/api/letters").status_code == 401
    assert send_photo(phone).status_code == 401


# ---------------------------------------------------------------- tenancy
def test_offices_cannot_see_each_other():
    hilsa, rajgir = login("clerk.hilsa"), login("sdo.rajgir")
    lid = hilsa.post("/api/letters/typed", json={"text": "हिलसा में सड़क टूटी है, गड्ढे बहुत हैं"}).json()["id"]
    assert rajgir.get(f"/api/letters/{lid}").status_code == 404
    assert rajgir.patch(f"/api/letters/{lid}", json={"status": "Resolved"}).status_code == 404
    assert rajgir.get(f"/api/letters/{lid}/image").status_code == 404
    assert all(l["id"] != lid for l in rajgir.get("/api/letters?view=all").json())
    assert rajgir.get("/api/summary").json()["today_new"] == 0


def test_district_admin_sees_all_offices():
    login("clerk.hilsa").post("/api/letters/typed", json={"text": "हिलसा में बिजली नहीं है 10 दिन से"})
    login("sdo.rajgir").post("/api/letters/typed", json={"text": "राजगीर में राशन नहीं मिल रहा महीनों से"})
    assert len(login("admin").get("/api/letters?view=all").json()) == 2


def test_cannot_upload_into_another_office():
    c = login("sdo.hilsa")
    rjg = login("sdo.rajgir").get("/api/auth/me").json()["office"]["id"]
    r = c.post("/api/letters/typed", json={"text": "some long complaint text here", "office_id": rjg})
    assert r.status_code == 404


# ---------------------------------------------------------------- phone capture
def test_pairing_code_is_single_use():
    c = login("clerk.hilsa")
    code = c.post("/api/devices/pair", json={}).json()["code"]
    p = TestClient(app)
    assert p.post("/api/devices/claim", json={"code": code}).status_code == 200
    assert p.post("/api/devices/claim", json={"code": code}).status_code == 400


def test_phone_token_cannot_read_letters():
    phone = link_phone(login("clerk.hilsa"))
    assert phone.get("/api/letters").status_code == 401


def test_offline_resend_is_stored_once():
    phone = link_phone(login("clerk.hilsa"))
    cid = str(uuid.uuid4())
    a, b = send_photo(phone, cid), send_photo(phone, cid)
    assert a.status_code == b.status_code == 201
    assert a.json()["id"] == b.json()["id"] and b.json()["created"] is False


def test_non_image_rejected():
    phone = link_phone(login("clerk.hilsa"))
    r = phone.post("/api/capture", files={"file": ("x.jpg", b"not an image", "image/jpeg")})
    assert r.status_code == 422


def test_photo_read_sorted_and_deadlined():
    ocr.set_engine(FakeOcr())
    clerk = login("clerk.hilsa")
    lid = send_photo(link_phone(clerk)).json()["id"]
    assert clerk.get(f"/api/letters/{lid}").json()["state"] == "queued"
    drain()
    l = clerk.get(f"/api/letters/{lid}").json()
    assert l["state"] == "ready"
    assert l["category"] == "Water / Jal"
    assert l["priority"] == "High"           # "पानी नहीं" is an urgent phrase
    assert l["case_no"].startswith("HLS-")
    assert l["complainant_name"] == "रामेश्वर प्रसाद"
    assert date.fromisoformat(l["due_on"]) <= date.today() + timedelta(days=3)


def test_without_ai_key_letter_waits_for_typing():
    clerk = login("clerk.hilsa")
    lid = send_photo(link_phone(clerk)).json()["id"]
    drain()
    assert clerk.get(f"/api/letters/{lid}").json()["state"] == "needs_text"
    r = clerk.patch(f"/api/letters/{lid}", json={"transcription": "ग्राम कोरमा में पेंशन चार महीने से नहीं मिली"})
    assert r.json()["state"] == "ready" and r.json()["category"] == "Pension / Samajik Suraksha"


def test_unreadable_photo_goes_to_clerk():
    ocr.set_engine(FakeOcr(legibility=0.05))
    clerk = login("clerk.hilsa")
    lid = send_photo(link_phone(clerk)).json()["id"]
    drain()
    assert clerk.get(f"/api/letters/{lid}").json()["state"] == "needs_text"


def test_ocr_quota_error_retries_then_hands_to_clerk():
    fake = FakeOcr(fail_with=ocr.RetryableOcrError("429 quota"))
    ocr.set_engine(fake)
    clerk = login("clerk.hilsa")
    lid = send_photo(link_phone(clerk)).json()["id"]
    for _ in range(worker.MAX_ATTEMPTS):
        with session_scope() as db:   # skip the backoff wait
            for j in db.query(m.Job).filter(m.Job.state == "queued"):
                j.run_after = m.utcnow() - timedelta(seconds=1)
        drain()
    assert fake.calls == worker.MAX_ATTEMPTS
    assert clerk.get(f"/api/letters/{lid}").json()["state"] == "needs_text"


# ---------------------------------------------------------------- corrections & deadlines
def test_category_correction_is_recorded_and_moves_deadline():
    c = login("clerk.hilsa")
    l = c.post("/api/letters/typed", json={"text": "हमारे गाँव की ज़मीन का दाखिल खारिज नहीं हो रहा"}).json()
    r = c.patch(f"/api/letters/{l['id']}", json={"category": "Electricity / Bijli"}).json()
    assert r["category"] == "Electricity / Bijli"
    assert r["department"] == r["category_info"]["department"] != l["department"]
    hist = c.get(f"/api/letters/{l['id']}").json()["history"]
    assert hist[0]["field"] == "category" and hist[0]["new"] == "Electricity / Bijli"


def test_today_view_lists_overdue_first():
    c = login("clerk.hilsa")
    a = c.post("/api/letters/typed", json={"text": "बिजली नहीं है ट्रांसफार्मर जल गया"}).json()["id"]
    b = c.post("/api/letters/typed", json={"text": "स्कूल में शिक्षक नहीं आते पढ़ाई नहीं होती"}).json()["id"]
    with session_scope() as db:
        db.get(m.Letter, b).due_on = date.today() - timedelta(days=2)
        db.get(m.Letter, a).due_on = date.today() + timedelta(days=2)
    ids = [l["id"] for l in c.get("/api/letters?view=today").json()]
    assert ids[0] == b and a in ids
    s = c.get("/api/summary").json()
    assert s["overdue"] == 1


def test_resolve_and_retention_erases_personal_data():
    c = login("clerk.hilsa")
    lid = c.post("/api/letters/typed", json={"text": "मेरा नाम सीता देवी, ग्राम: बेलदारी, पानी की समस्या"}).json()["id"]
    c.patch(f"/api/letters/{lid}", json={"status": "Resolved"})
    with session_scope() as db:
        db.get(m.Letter, lid).resolved_at = m.utcnow() - timedelta(days=4000)
    with session_scope() as db:
        assert run_retention(db) == 1
    l = c.get(f"/api/letters/{lid}").json()
    assert l["erased"] and l["transcription"] is None and l["complainant_name"] is None
    assert l["category"] == "Water / Jal"     # statistics survive


def test_audit_log_never_contains_letter_text():
    c = login("clerk.hilsa")
    c.post("/api/letters/typed", json={"text": "मेरा नाम सीता देवी, फोन 9876543210, पानी नहीं"})
    with session_scope() as db:
        dumped = " ".join(str(a.detail) + str(a.target) for a in db.query(m.AuditLog))
    assert "सीता" not in dumped and "9876543210" not in dumped


# ---------------------------------------------------------------- PII masking
def test_mask_hides_identifiers():
    out = mask("मेरा नाम सीता देवी है, फोन +91 98765 43210, आधार 2345 6789 0123, mail a.b@x.in")
    assert "सीता" not in out and "98765" not in out and "2345" not in out and "a.b@x.in" not in out
    assert "[PHONE]" in out and "[AADHAAR]" in out and "[EMAIL]" in out
