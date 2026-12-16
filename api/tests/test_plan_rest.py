"""The rest of the original plan: departments, escalation, reminders, sending,
consent, deadlines, licences, scans, model routing."""
from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import select

from ngis import drafts, gemini, mail, ocr, reminders
from ngis import models as m
from ngis.database import session_scope

from .conftest import login
from .test_phase2 import typed
from .test_phase3 import HINDI, FakeWriter, _make_late, _sent


def test_suggested_department_needs_sdo_approval():
    clerk, sdo, other = login("clerk.hilsa"), login("sdo.hilsa"), login("sdo.rajgir")
    l = typed(clerk, HINDI)
    cid = clerk.post("/api/category-suggestions", json={"name": "बाढ़ राहत", "letter_id": l["id"]}).json()["id"]
    url = f"/api/letters/{l['id']}"
    assert clerk.patch(url, json={"category": "बाढ़ राहत"}).status_code == 422
    assert clerk.post(f"/api/category-suggestions/{cid}", json={"approve": True}).status_code == 403
    assert other.post(f"/api/category-suggestions/{cid}", json={"approve": True}).status_code == 404
    assert sdo.post(f"/api/category-suggestions/{cid}", json={"approve": True}).status_code == 200
    assert clerk.patch(url, json={"category": "बाढ़ राहत"}).json()["category"] == "बाढ़ राहत"
    assert "बाढ़ राहत" in [c["category"] for c in clerk.get("/api/categories").json()]
    assert "बाढ़ राहत" not in [c["category"] for c in other.get("/api/categories").json()]


def test_declined_suggestion_disappears():
    sdo = login("sdo.hilsa")
    l = typed(sdo, HINDI)
    cid = sdo.post("/api/category-suggestions", json={"name": "Parks", "letter_id": l["id"]}).json()["id"]
    sdo.post(f"/api/category-suggestions/{cid}", json={"approve": False})
    assert sdo.get("/api/category-suggestions").json() == []


def test_office_sets_its_own_deadline():
    sdo = login("sdo.hilsa")
    assert login("clerk.hilsa").post("/api/deadlines", json={"category": "Roads / Sadak", "days": 9}).status_code == 403
    assert sdo.post("/api/deadlines", json={"category": "Roads / Sadak", "days": 9}).status_code == 200
    l = typed(sdo, HINDI)
    sdo.patch(f"/api/letters/{l['id']}", json={"priority": "Medium"})
    due = sdo.patch(f"/api/letters/{l['id']}", json={"category": "Roads / Sadak"}).json()["due_on"]
    assert due == str(m.ist_date() + timedelta(days=9))
    days = {c["category"]: c["sla_days"] for c in login("sdo.rajgir").get("/api/categories").json()}
    assert days["Roads / Sadak"] == 30


def test_departments_counts_overdue_with_the_officers_number():
    c = login("sdo.hilsa")
    l = typed(c, HINDI)
    c.post("/api/officers", json={"category": l["category"], "name": "JE", "designation": "Engineer", "phone": "9123456780"})
    with session_scope() as db:
        db.get(m.Letter, l["id"]).due_on = m.ist_date() - timedelta(days=2)
    d = c.get("/api/departments").json()
    assert d == [{"category": l["category"], "icon": d[0]["icon"], "open": 1, "overdue": 1, "officer": "JE", "phone": "9123456780"}]
    assert login("sdo.rajgir").get("/api/departments").json() == []


def test_escalation_reaches_the_district():
    sdo, admin = login("sdo.hilsa"), login("admin")
    l = typed(sdo, HINDI)
    url = f"/api/letters/{l['id']}/escalate"
    assert login("clerk.hilsa").post(url, json={}).status_code == 403
    assert login("sdo.rajgir").post(url, json={}).status_code == 404
    assert sdo.post(url, json={"reason": "तीन बार लिखा, जवाब नहीं"}).status_code == 201
    assert [x["id"] for x in admin.get("/api/escalations").json()] == [l["id"]]
    assert login("sdo.rajgir").get("/api/escalations").json() == []
    assert admin.post(url + "/close").status_code == 200
    assert admin.get("/api/escalations").json() == []


def test_reminder_is_prepared_once_and_waits_for_a_person():
    c = login("clerk.hilsa")
    l = typed(c, HINDI)
    _sent(c, l["id"])
    assert reminders.prepare() == 0                        # not late yet
    _make_late()
    assert reminders.prepare() == 1 and reminders.prepare() == 0
    with session_scope() as db:
        db.scalar(select(m.Reminder)).body = "तैयार याद-पत्र"
    url = f"/api/letters/{l['id']}/draft-email"
    assert c.post(url, json={"kind": "reminder"}).json()["body"] == "तैयार याद-पत्र"
    _sent(c, l["id"])                                      # written again: the old one no longer applies
    assert c.post(url, json={"kind": "reminder"}).json()["body"] != "तैयार याद-पत्र"


def test_no_reminder_for_resolved_cases():
    c = login("clerk.hilsa")
    l = typed(c, HINDI)
    _sent(c, l["id"])
    _make_late()
    c.patch(f"/api/letters/{l['id']}", json={"status": "Resolved"})
    assert reminders.prepare() == 0


def test_drafts_learn_from_what_was_actually_sent():
    c = login("clerk.hilsa")
    first, second = typed(c, HINDI), typed(c, HINDI)
    c.post(f"/api/letters/{first['id']}/followups", json={"body": "आदरणीय अभियंता जी, सादर निवेदन है। फोन 9876543210"})
    w = FakeWriter()
    drafts.set_writer(w)
    c.post(f"/api/letters/{second['id']}/draft-email", json={})
    assert "आदरणीय अभियंता जी" in w.prompts[0] and "9876543210" not in w.prompts[0]
    other = login("sdo.rajgir")
    other.post(f"/api/letters/{typed(other, HINDI)['id']}/draft-email", json={})
    assert "आदरणीय अभियंता जी" not in w.prompts[1]


def _officer(c, category):
    return c.post("/api/officers", json={"category": category, "name": "JE", "designation": "Engineer", "email": "je@example.org"}).json()["id"]


def test_send_email_from_the_app(monkeypatch):
    sent = []
    monkeypatch.setattr(mail, "configured", lambda: True)
    monkeypatch.setattr(mail, "send", lambda *a: sent.append(a))
    sdo = login("sdo.hilsa")
    l = typed(sdo, HINDI)
    oid = _officer(sdo, l["category"])
    url, msg = f"/api/letters/{l['id']}/send-email", {"officer_id": oid, "subject": "शिकायत", "body": "कृपया देखें"}
    assert login("clerk.hilsa").post(url, json=msg).status_code == 403
    assert login("sdo.rajgir").post(url, json=msg).status_code == 404
    assert sdo.post(url, json={**msg, "subject": "a\r\nBcc: x@y.z"}).status_code == 422
    assert sent == []
    assert sdo.post(url, json=msg).status_code == 201
    assert sent == [("je@example.org", "शिकायत", "कृपया देखें")]
    assert sdo.get(f"/api/letters/{l['id']}/followups").json()[0]["replied_at"] is None


def test_failed_send_is_not_recorded_as_sent(monkeypatch):
    def boom(*_):
        raise OSError("down")
    monkeypatch.setattr(mail, "configured", lambda: True)
    monkeypatch.setattr(mail, "send", boom)
    sdo = login("sdo.hilsa")
    l = typed(sdo, HINDI)
    r = sdo.post(f"/api/letters/{l['id']}/send-email", json={"officer_id": _officer(sdo, l["category"]), "subject": "ab", "body": "cd"})
    assert r.status_code == 502
    assert sdo.get(f"/api/letters/{l['id']}/followups").json() == []


def test_consent_recorded_then_withdrawn_erases():
    clerk, sdo = login("clerk.hilsa"), login("sdo.hilsa")
    l = typed(clerk, HINDI)
    url = f"/api/letters/{l['id']}"
    assert clerk.post(url + "/consent", json={"status": "given"}).status_code == 200
    assert clerk.get(url).json()["consent"] == "given"
    assert clerk.post(url + "/consent", json={"status": "withdrawn"}).status_code == 403
    assert sdo.post(url + "/consent", json={"status": "withdrawn"}).status_code == 200
    after = clerk.get(url).json()
    assert after["erased"] and after["transcription"] is None and after["consent"] == "withdrawn"


def test_erasure_reaches_every_new_table():
    sdo = login("sdo.hilsa")
    l = typed(sdo, HINDI)
    sdo.post(f"/api/letters/{l['id']}/followups", json={"body": "गीता देवी की शिकायत"})
    _make_late()
    assert reminders.prepare() == 1
    sdo.post(f"/api/letters/{l['id']}/escalate", json={"reason": "गीता देवी ने तीन बार लिखा"})
    sdo.post(f"/api/letters/{l['id']}/consent", json={"status": "withdrawn"})
    with session_scope() as db:
        assert db.get(m.DraftExample, l["id"]) is None
        assert db.scalar(select(m.Reminder)) is None
        assert db.get(m.Escalation, l["id"]).reason is None


def test_only_admin_sets_a_licence():
    sdo, admin = login("sdo.hilsa"), login("admin")
    oid = typed(sdo, HINDI)["office_id"]
    body = {"office_id": oid, "valid_until": "2027-12-31", "yearly_fee": 12000}
    assert sdo.post("/api/licences", json=body).status_code == 403
    assert admin.post("/api/licences", json=body).status_code == 200
    assert sdo.get("/api/statement").json()["offices"][0]["licence"] == {"valid_until": "2027-12-31", "yearly_fee": 12000}


def test_photo_of_a_circular(monkeypatch):
    from .conftest import jpeg_bytes
    c = login("sdo.hilsa")
    up = lambda: c.post("/api/rules", data={"title": "फ़ोटो"}, files={"file": ("c.jpg", jpeg_bytes())})  # noqa: E731
    assert up().status_code == 422                          # no AI: says so
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "_read_document", lambda raw, mime: "हैंडपंप तीन दिन में देखा जाए।<<<PAGE>>>राशन की जाँच पंद्रह दिन में।")
    assert up().status_code == 201
    p = c.post("/api/rules/ask", json={"question": "राशन जाँच"}).json()["passages"]
    assert p[0]["page"] == 2


def test_hard_handwriting_goes_to_the_strong_model(monkeypatch):
    monkeypatch.setattr(gemini, "client", lambda **_: None)
    calls = []

    def fake(self, jpeg, model):
        calls.append(model)
        return ocr.OcrResult(transcription=model, summary_en="x", legibility=scores[model])
    monkeypatch.setattr(ocr.GeminiOcr, "_read", fake)
    e = ocr.GeminiOcr("everyday", "strong")
    scores = {"everyday": 0.9, "strong": 0.95}
    assert e.read(b"").transcription == "everyday" and calls == ["everyday"]
    calls.clear()
    scores = {"everyday": 0.3, "strong": 0.8}
    assert e.read(b"").transcription == "strong" and calls == ["everyday", "strong"]


def test_india_region_is_used_when_configured(monkeypatch):
    from google import genai
    seen = {}
    monkeypatch.setattr(genai, "Client", lambda **kw: seen.update(kw))
    monkeypatch.setattr(gemini, "settings", SimpleNamespace(vertex_project="p", vertex_location="asia-south1", gemini_api_key=""))
    gemini.client()
    assert seen["vertexai"] is True and seen["location"] == "asia-south1" and "api_key" not in seen
