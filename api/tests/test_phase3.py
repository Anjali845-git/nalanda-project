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
