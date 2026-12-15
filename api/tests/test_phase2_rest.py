"""Translation, erasure of copies, monthly score, and the database's own wall
between offices (that part runs on Postgres only)."""
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from ngis import models as m
from ngis import pii, translate
from ngis.database import SessionLocal, apply_tenant_scope, is_postgres, session_scope
from ngis.letters import run_retention

from .conftest import login
from .test_phase2 import typed

HINDI = "ग्राम: बेलदारी में हैंडपंप खराब है। मेरा नाम गीता देवी, फोन 9876543210"


class FakeTranslator:
    def __init__(self, reply=None, fail=None):
        self.seen, self.reply, self.fail = [], reply, fail

    def translate(self, text, lang):
        self.seen.append((text, lang))
        if self.fail:
            raise self.fail
        return self.reply or f"EN: {text}"


def test_translation_hides_personal_details_and_is_saved():
    fake = FakeTranslator()
    translate.set_translator(fake)
    c = login("clerk.hilsa")
    l = typed(c, HINDI)
    assert c.get(f"/api/letters/{l['id']}").json()["features"]["translate"] is True
    r = c.post(f"/api/letters/{l['id']}/translate", json={}).json()
    sent, lang = fake.seen[0]
    assert lang == "en" and "गीता" not in sent and "9876543210" not in sent
    assert "गीता देवी" in r["text"] and "9876543210" in r["text"] and r["complete"]
    c.post(f"/api/letters/{l['id']}/translate", json={})
    assert len(fake.seen) == 1                                   # second time: from the database
    assert c.get(f"/api/letters/{l['id']}").json()["translation"]["text"] == r["text"]
    f = c.get(f"/api/letters/{l['id']}/forwarding?lang=en").json()
    assert f["ai_translated"] and "EN: " in f["body"]
    assert not c.get(f"/api/letters/{l['id']}/forwarding?lang=hi").json()["ai_translated"]
    c.patch(f"/api/letters/{l['id']}", json={"transcription": HINDI + " कृपया मदद करें"})
    assert c.get(f"/api/letters/{l['id']}").json()["translation"] is None   # text changed: stale


def test_lost_name_is_flagged():
    translate.set_translator(FakeTranslator(reply="The handpump is broken."))
    c = login("clerk.hilsa")
    assert c.post(f"/api/letters/{typed(c, HINDI)['id']}/translate", json={}).json()["complete"] is False


def test_english_letter_goes_to_hindi():
    fake = FakeTranslator(reply="चापाकल खराब है")
    translate.set_translator(fake)
    c = login("clerk.hilsa")
    c.post(f"/api/letters/{typed(c, 'The handpump in our village is broken')['id']}/translate", json={})
    assert fake.seen[0][1] == "hi"


def test_translation_refusals():
    c = login("sdo.hilsa")
    url = f"/api/letters/{typed(c, HINDI)['id']}/translate"
    assert c.post(url, json={}).status_code == 503               # no AI key
    translate.set_translator(FakeTranslator(fail=translate.TranslateBusy()))
    assert c.post(url, json={}).status_code == 503
    translate.set_translator(FakeTranslator(fail=RuntimeError("boom")))
    assert c.post(url, json={}).status_code == 502
    translate.set_translator(FakeTranslator())
    assert login("sdo.rajgir").post(url, json={}).status_code == 404
    c.post("/api/features", json={"key": "translate", "enabled": False})
    assert c.post(url, json={}).status_code == 403


def test_shield_keeps_ordinary_words_and_restores():
    src = "मैं गरीब किसान हूँ। मैं राम कुमार, आधार 2345 6789 0123, फोन ९८७६५ ४३२१०। I am a widow."
    out, originals = pii.shield(src)
    assert "गरीब किसान" in out and "a widow" in out
    for secret in ("राम कुमार", "2345 6789 0123", "९८७६५ ४३२१०"):
        assert secret not in out
    assert pii.restore(out, originals) == src


def test_erasure_also_wipes_history_and_translations():
    translate.set_translator(FakeTranslator())
    c = login("clerk.hilsa")
    lid = typed(c, HINDI)["id"]
    c.post(f"/api/letters/{lid}/translate", json={})
    c.patch(f"/api/letters/{lid}", json={"transcription": HINDI + " सुधार", "complainant_name": "गीता कुमारी"})
    c.patch(f"/api/letters/{lid}", json={"status": "Resolved"})
    with session_scope() as db:
        db.get(m.Letter, lid).resolved_at = m.utcnow() - timedelta(days=4000)
    with session_scope() as db:
        assert run_retention(db) == 1
    with session_scope() as db:
        left = " ".join(f"{x.old_value} {x.new_value}" for x in db.scalars(select(m.Correction)))
        assert "गीता" not in left and "9876543210" not in left and "Resolved" in left
        assert db.scalars(select(m.Translation)).all() == []


def test_monthly_score():
    c = login("sdo.hilsa")
    a, b = typed(c, HINDI), typed(c, "ग्राम: तेलमर में बिजली नहीं है")
    c.post(f"/api/letters/{a['id']}/confirm")
    c.patch(f"/api/letters/{b['id']}", json={"category": "Other / Anya"})
    with session_scope() as db:
        db.scalar(select(m.Correction).where(m.Correction.letter_id == a["id"])).at = m.utcnow() - timedelta(days=45)
    r = c.get("/api/accuracy").json()
    assert (r["checked"], r["right"]) == (1, 0)                  # last 30 days only
    assert [(x["checked"], x["percent"]) for x in r["months"]] == [(1, 100), (1, 0)]
    assert r["read_by_ai"] == 0


@pytest.mark.skipif(not is_postgres(), reason="row-level security exists only on Postgres")
def test_database_itself_separates_offices():
    typed(login("sdo.hilsa"), HINDI)
    typed(login("sdo.rajgir"), HINDI)
    with session_scope() as db:
        hilsa = db.scalar(select(m.Unit.id).where(m.Unit.code == "HLS"))
        rajgir = db.scalar(select(m.Unit.id).where(m.Unit.code == "RJG"))
        assert len(db.scalars(select(m.Letter.id)).all()) == 2
    with SessionLocal() as db:                                   # no office set: nothing is visible
        assert db.scalars(select(m.Letter.id)).all() == []
    with SessionLocal() as db:                                   # a query that forgot its office filter
        apply_tenant_scope(db, [hilsa])
        assert db.scalars(select(m.Letter.unit_id)).all() == [hilsa]
        with pytest.raises(Exception, match="row-level security"):
            db.execute(text("INSERT INTO events (unit_id, kind, at) VALUES (:u, 'x', now())"), {"u": rajgir})
