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
    monkeypatch.setattr(usage, "limits", lambda: {"read": 5, "translate": 5, "draft": 5, "assist": 5, "search": 5, **kw})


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


# ------------------------------------------------------------ the agent
class Script:
    """A model that says these things in order, and remembers what it was asked."""
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def write(self, prompt):
        self.prompts.append(prompt)
        return self.replies.pop(0)


def test_advice_without_a_model():
    c = login("clerk.hilsa")
    r = c.post(f"/api/letters/{typed(c, HINDI)['id']}/advice").json()
    assert r["ai"] is False and any("अधिकारी" in s for s in r["steps"])


def test_agent_uses_tools_then_answers_without_seeing_personal_details():
    from ngis import llm
    s = Script('{"tool": "officer", "input": ""}', '{"tool": "replies"}', '{"steps": ["अधिकारी जोड़ें।"]}')
    llm.set_model(s)
    c = login("clerk.hilsa")
    r = c.post(f"/api/letters/{typed(c, HINDI)['id']}/advice").json()
    assert r == {"steps": ["अधिकारी जोड़ें।"], "ai": True, "looked_at": ["case_facts", "officer", "replies"]}
    assert all("9876543210" not in p and "गीता" not in p for p in s.prompts)
    assert '"added": false' in s.prompts[1]


def test_agent_that_misbehaves_falls_back_to_rules():
    from ngis import llm
    c = login("clerk.hilsa")
    url = f"/api/letters/{typed(c, HINDI)['id']}/advice"
    for replies in (["not json"], ['{"tool": "delete_everything"}'], ['{"tool": "officer"}'] * 5):
        llm.set_model(Script(*replies))
        assert c.post(url).json()["ai"] is False


def test_advice_is_private_to_the_office():
    c = login("clerk.hilsa")
    i = typed(c, HINDI)["id"]
    assert login("sdo.rajgir").post(f"/api/letters/{i}/advice").status_code == 404


# ------------------------------------------------------------ rules (RAG)
RULE = "चापाकल मरम्मत: खराब हैंडपंप की शिकायत मिलने पर कनीय अभियंता तीन दिन में निरीक्षण करेंगे।"


def _add_rule(c, **kw):
    return c.post("/api/rules", data={"title": "नमूना परिपत्र", "text": RULE}, **kw)


def test_rules_search_without_a_model():
    c = login("sdo.hilsa")
    assert _add_rule(c).status_code == 201
    r = c.post("/api/rules/ask", json={"question": "हैंडपंप खराब हो तो क्या करें"}).json()
    assert r["answer"] is None and "तीन दिन" in r["passages"][0]["text"]


def test_rules_answer_is_grounded_in_retrieved_passages():
    from ngis import llm
    s = Script("तीन दिन में निरीक्षण [1]")
    llm.set_model(s)
    c = login("sdo.hilsa")
    _add_rule(c)
    r = c.post("/api/rules/ask", json={"question": "हैंडपंप कब तक देखेंगे"}).json()
    assert r["answer"].endswith("[1]") and "कनीय अभियंता" in s.prompts[0]


def test_no_passage_means_no_model_call():
    from ngis import llm
    s = Script()
    llm.set_model(s)
    c = login("sdo.hilsa")
    r = c.post("/api/rules/ask", json={"question": "हैंडपंप कब तक देखेंगे"}).json()
    assert r == {"answer": None, "passages": []} and s.prompts == []


def test_rules_stay_in_their_office_and_clerks_cannot_add_them():
    c = login("sdo.hilsa")
    doc = _add_rule(c).json()
    o = login("sdo.rajgir")
    assert o.get("/api/rules").json() == []
    assert o.post("/api/rules/ask", json={"question": "हैंडपंप खराब"}).json()["passages"] == []
    assert o.post(f"/api/rules/{doc['id']}/remove").status_code == 404
    assert _add_rule(login("clerk.hilsa")).status_code == 403
    assert c.post(f"/api/rules/{doc['id']}/remove").status_code == 200
    assert c.get("/api/rules").json() == []


def test_rules_reject_unreadable_files():
    c = login("sdo.hilsa")
    for name, raw in (("a.exe", b"MZ"), ("a.pdf", b"%PDF-broken"), ("a.txt", b"\xff\xfe\xff")):
        r = c.post("/api/rules", data={"title": "test"}, files={"file": (name, raw)})
        assert r.status_code == 422, name


# ------------------------------------------------------------ local model
def test_ollama_provider_speaks_its_api(monkeypatch):
    import httpx

    from ngis import llm
    seen = {}

    def post(url, **kw):
        seen.update(url=url, **kw["json"])
        return httpx.Response(200, json={"response": "नमस्ते"}, request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx, "post", post)
    assert llm.Ollama("http://localhost:11434/", "qwen2.5:7b").write("hi") == "नमस्ते"
    assert seen == {"url": "http://localhost:11434/api/generate", "model": "qwen2.5:7b", "prompt": "hi", "stream": False}


# ------------------------------------------------------------ monitoring and statement
def test_status_is_scoped_and_server_numbers_are_admin_only():
    c = login("clerk.hilsa")
    typed(c, HINDI)
    _photo(c)
    assert c.get("/api/status").status_code == 403
    s = login("sdo.hilsa").get("/api/status").json()
    assert s["letters"] == 2 and s["photos_in_queue"] == 1 and "server" not in s
    assert login("sdo.rajgir").get("/api/status").json()["letters"] == 0
    assert login("admin").get("/api/status").json()["server"]["requests"] > 0


def test_statement_counts_one_months_use_per_office():
    from ngis import usage
    c = login("sdo.hilsa")
    l = typed(c, HINDI)
    c.patch(f"/api/letters/{l['id']}", json={"status": "Resolved"})
    usage.take(l["office_id"], "draft")
    s = c.get("/api/statement").json()
    assert s["offices"] == [{"id": l["office_id"], "licence": None, "name": "Hilsa", "name_hi": None, "code": "HLS", "received": 1, "resolved": 1,
                             "ai": {"read": 0, "translate": 0, "draft": 1, "assist": 0}}]
    assert c.get("/api/statement?month=2020-01").json()["offices"][0]["received"] == 0
    assert {o["code"] for o in login("admin").get("/api/statement").json()["offices"]} == {"HLS", "RJG"}
    assert login("clerk.hilsa").get("/api/statement").status_code == 403
    assert c.get("/api/statement?month=nonsense").status_code == 422


def test_analytics_counts_by_block():
    from ngis import geo
    assert geo.canonical_block("हिलसा प्रखंड") == "Hilsa"
    assert geo.canonical_block("Karai Parsurai block") == "Karai Parsurai"
    assert geo.canonical_block("Patna") is None
    assert login("clerk.hilsa").get("/api/analytics").status_code == 403
    body = login("sdo.hilsa").get("/api/analytics").json()
    assert [b["block"] for b in body["blocks"]] == geo.HILSA_BLOCKS
    assert len(body["months"]) == 6 and "flow" in body and "unplaced" in body


def test_original_demo_filters_and_brief():
    """The old demo's Today's Brief figures and Complaint Register filters."""
    client = login("sdo.hilsa")
    s = client.get("/api/summary").json()
    assert {"total", "high", "pending", "resolved_all", "top_block", "top_category"} <= s.keys()
    allrows = client.get("/api/letters?view=all&limit=200").json()
    high = client.get("/api/letters?view=all&priority=High&limit=200").json()
    assert {r["priority"] for r in high} <= {"High"} and len(high) == sum(r["priority"] == "High" for r in allrows)
    oldest = client.get("/api/letters?view=open&sort=oldest&limit=5").json()
    assert [r["received_at"] for r in oldest] == sorted(r["received_at"] for r in oldest)
    assert client.get("/api/letters?view=all&date_from=2999-01-01").json() == []
