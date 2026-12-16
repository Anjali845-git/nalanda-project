"""Draft emails to the officer, and reply tracking."""
from datetime import timedelta

from sqlalchemy import select

from ngis import drafts
from ngis import models as m
from ngis.database import session_scope
from ngis.letters import erase_personal_data

from .conftest import login
from .test_phase2 import typed

HINDI = "ग्राम: बेलदारी में हैंडपंप खराब है। मेरा नाम गीता देवी, फोन 9876543210"


class FakeWriter:
    def __init__(self, reply="कृपया हैंडपंप ठीक कराएँ।", fail=None):
        self.prompts, self.reply, self.fail = [], reply, fail

    def write(self, prompt):
        self.prompts.append(prompt)
        if self.fail:
            raise self.fail
        return self.reply


def _sent(c, letter_id):
    r = c.post(f"/api/letters/{letter_id}/followups", json={})
    assert r.status_code == 201, r.text
    return r.json()


def _make_late():
    with session_scope() as db:
        for f in db.scalars(select(m.Followup)):
            f.expect_by = m.ist_date() - timedelta(days=1)


def test_template_works_without_ai_and_has_no_personal_details():
    c = login("clerk.hilsa")
    l = typed(c, HINDI)
    for lang in ("hi", "en"):
        for kind in ("first", "reminder"):
            r = c.post(f"/api/letters/{l['id']}/draft-email", json={"lang": lang, "kind": kind}).json()
            assert r["ai"] is False and l["case_no"] in r["body"]
            assert "गीता" not in r["body"] and "9876543210" not in r["body"]


def test_ai_never_sees_or_returns_the_phone_number():
    w = FakeWriter(reply="चापाकल खराब है। संपर्क 9876543210")
    drafts.set_writer(w)
    c = login("clerk.hilsa")
    r = c.post(f"/api/letters/{typed(c, HINDI)['id']}/draft-email", json={}).json()
    assert "9876543210" not in w.prompts[0] and "गीता" not in w.prompts[0]
    assert r["ai"] is True and "9876543210" not in r["body"]


def test_ai_failure_falls_back_to_template():
    drafts.set_writer(FakeWriter(fail=RuntimeError("boom")))
    c = login("clerk.hilsa")
    r = c.post(f"/api/letters/{typed(c, HINDI)['id']}/draft-email", json={})
    assert r.status_code == 200 and r.json()["ai"] is False


def test_sent_then_late_then_replied():
    c = login("clerk.hilsa")
    l = typed(c, HINDI)
    f = _sent(c, l["id"])
    assert not f["late"]
    assert c.get(f"/api/letters/{l['id']}").json()["status"] == "In Progress"
    assert c.get("/api/followups/late").json() == []
    _make_late()
    assert [x["id"] for x in c.get("/api/followups/late").json()] == [l["id"]]
    assert _sent(c, l["id"])["id"] == f["id"]          # a reminder restarts the same wait
    assert c.get("/api/followups/late").json() == []
    r = c.post(f"/api/followups/{f['id']}/reply", json={"note": "मिस्त्री भेजा गया"})
    assert r.status_code == 200 and r.json()["replied_at"]
    assert c.post(f"/api/followups/{f['id']}/reply", json={}).status_code == 409


def test_resolved_cases_are_not_chased():
    c = login("clerk.hilsa")
    l = typed(c, HINDI)
    _sent(c, l["id"])
    _make_late()
    c.patch(f"/api/letters/{l['id']}", json={"status": "Resolved"})
    assert c.get("/api/followups/late").json() == []
    assert c.post(f"/api/letters/{l['id']}/followups", json={}).status_code == 409


def test_other_offices_cannot_see_or_touch():
    c = login("clerk.hilsa")
    l = typed(c, HINDI)
    f = _sent(c, l["id"])
    _make_late()
    o = login("sdo.rajgir")
    assert o.get("/api/followups/late").json() == []
    assert o.get(f"/api/letters/{l['id']}/followups").status_code == 404
    assert o.post(f"/api/letters/{l['id']}/draft-email", json={}).status_code == 404
    assert o.post(f"/api/followups/{f['id']}/reply", json={}).status_code == 404


def test_office_can_switch_it_off():
    c = login("sdo.hilsa")
    l = typed(c, HINDI)
    c.post("/api/features", json={"key": "followups", "enabled": False})
    assert c.post(f"/api/letters/{l['id']}/draft-email", json={}).status_code == 403


def test_erasure_wipes_the_reply_note():
    c = login("clerk.hilsa")
    l = typed(c, HINDI)
    f = _sent(c, l["id"])
    c.post(f"/api/followups/{f['id']}/reply", json={"note": "गीता देवी से बात हुई"})
    with session_scope() as db:
        erase_personal_data(db, db.get(m.Letter, l["id"]))
    with session_scope() as db:
        assert db.get(m.Followup, f["id"]).note is None


# ------------------------------------------------------------ daily AI limits
def _limits(monkeypatch, **kw):
    from ngis import usage
    monkeypatch.setattr(usage, "limits", lambda: {"read": 5, "translate": 5, "draft": 5, **kw})


def test_drafts_fall_back_to_the_template_at_the_limit(monkeypatch):
    _limits(monkeypatch, draft=2)
    w = FakeWriter()
    drafts.set_writer(w)
    c = login("clerk.hilsa")
    url = f"/api/letters/{typed(c, HINDI)['id']}/draft-email"
    assert [c.post(url, json={}).json()["ai"] for _ in range(3)] == [True, True, False]
    assert len(w.prompts) == 2
    assert c.get("/api/ai-usage").json()["draft"] == {"used": 2, "limit": 2}


def test_each_office_has_its_own_limit(monkeypatch):
    from ngis import usage
    _limits(monkeypatch, read=1)
    with session_scope() as db:
        a, b = db.scalars(select(m.Unit.id).where(m.Unit.code.in_(["HLS", "RJG"]))).all()
    assert usage.take(a, "read") and not usage.take(a, "read") and usage.take(b, "read")


def test_translation_stops_at_the_limit(monkeypatch):
    from ngis import translate

    from .test_phase2_rest import FakeTranslator
    _limits(monkeypatch, translate=0)
    fake = FakeTranslator()
    translate.set_translator(fake)
    c = login("clerk.hilsa")
    assert c.post(f"/api/letters/{typed(c, HINDI)['id']}/translate", json={}).status_code == 429
    assert fake.seen == []


def test_photo_waits_to_be_typed_at_the_limit(monkeypatch):
    from ngis import ocr, worker

    from .conftest import FakeOcr, jpeg_bytes
    _limits(monkeypatch, read=0)
    fake = FakeOcr()
    ocr.set_engine(fake)
    c = login("clerk.hilsa")
    r = c.post("/api/letters/upload", files={"file": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 201
    assert worker.run_once()
    l = c.get(f"/api/letters/{r.json()['id']}").json()
    assert fake.calls == 0 and l["state"] == "needs_text" and l["has_image"]


# ------------------------------------------------------------ MCP server
def test_mcp_output_carries_no_personal_data():
    import ngis_mcp
    c = login("clerk.hilsa")
    typed(c, HINDI)
    rows = c.get("/api/letters?view=open").json()
    assert rows
    for row in rows:
        out = ngis_mcp.safe({**row, "complainant_phone": "9876543210", "transcription": HINDI, "new_field": "x"})
        assert out["case_no"] and set(out) <= set(ngis_mcp.SAFE)
        assert "गीता" not in str(out) and "बेलदारी" not in str(out) and "9876543210" not in str(out)


# ------------------------------------------------------------ photos without typing
def _photo(c):
    from .conftest import jpeg_bytes
    r = c.post("/api/letters/upload", files={"file": ("a.jpg", jpeg_bytes(), "image/jpeg")})
    assert r.status_code == 201
    return r.json()["id"]


def test_photo_becomes_a_case_with_one_tap_and_no_ai():
    from ngis import worker
    c = login("clerk.hilsa")
    i = _photo(c)
    assert worker.run_once()
    assert c.post(f"/api/letters/{i}/read").status_code == 503          # no key yet
    r = c.post(f"/api/letters/{i}/file", json={"category": "Roads / Sadak"}).json()
    assert r["state"] == "ready" and r["case_no"] and r["due_on"] and r["transcription"] is None


def test_reading_later_keeps_the_department_a_person_chose():
    from ngis import ocr, worker

    from .conftest import FakeOcr
    c = login("clerk.hilsa")
    i = _photo(c)
    assert worker.run_once()
    filed = c.post(f"/api/letters/{i}/file", json={"category": "Roads / Sadak"}).json()
    c.patch(f"/api/letters/{i}", json={"status": "In Progress"})
    ocr.set_engine(FakeOcr())                                             # a key was added
    assert c.post(f"/api/letters/{i}/read").status_code == 200
    assert worker.run_once()
    l = c.get(f"/api/letters/{i}").json()
    assert "हैंडपंप" in l["transcription"] and l["category"] == "Roads / Sadak"
    assert l["status"] == "In Progress" and l["case_no"] == filed["case_no"] and l["due_on"] == filed["due_on"]


def test_over_the_limit_photo_is_queued_for_tomorrow(monkeypatch):
    from ngis import ocr, worker

    from .conftest import FakeOcr
    _limits(monkeypatch, read=0)
    ocr.set_engine(FakeOcr())
    c = login("clerk.hilsa")
    i = _photo(c)
    assert worker.run_once()
    with session_scope() as db:
        job = db.scalar(select(m.Job).where(m.Job.letter_id == i, m.Job.state == "queued"))
        assert job and job.run_after > m.utcnow()
    assert not worker.run_once()                                          # not before tomorrow


def test_cannot_file_another_offices_photo():
    c = login("clerk.hilsa")
    i = _photo(c)
    assert login("sdo.rajgir").post(f"/api/letters/{i}/file", json={"category": "Roads / Sadak"}).status_code == 404
