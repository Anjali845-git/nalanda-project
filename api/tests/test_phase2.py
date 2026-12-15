import pytest

from ngis import models as m
from ngis.database import session_scope
from ngis.similar import rank

from .conftest import PASSWORD, login
from fastapi.testclient import TestClient
from ngis.main import app


def typed(c, text):
    r = c.post("/api/letters/typed", json={"text": text})
    assert r.status_code == 201, r.text
    return r.json()


A = "ग्राम: बेलदारी वार्ड 4 में हैंडपंप दो महीने से खराब है, पानी नहीं आ रहा"
B = "ग्राम: बेलदारी के टोले में चापाकल टूट गया, पीने का पानी नहीं मिलता"
OTHER_VILLAGE = "ग्राम: कोरमा में नल का पानी गंदा आता है, पाइप बदलवाएं"


def test_failed_login_is_audited():
    TestClient(app).post("/api/auth/login", json={"username": "sdo.hilsa", "password": "nope"})
    with session_scope() as db:
        assert db.query(m.AuditLog).filter_by(action="auth.login_failed").count() == 1


def test_forged_forwarded_header_does_not_dodge_rate_limit():
    c = TestClient(app)
    codes = [c.post("/api/auth/login", json={"username": "sdo.hilsa", "password": "nope"},
                    headers={"X-Forwarded-For": f"10.0.0.{i}"}).status_code for i in range(11)]
    assert codes[-1] == 429


def test_officer_forwarding_letter_and_contact_log():
    c = login("sdo.hilsa")
    l = typed(c, A)
    o = c.post("/api/officers", json={"category": l["category"], "name": "R. Kumar", "designation": "JE, PHED",
                                      "phone": "98765 43210", "email": "je@example.in"}).json()
    assert o["phone"] == "9876543210"
    f = c.get(f"/api/letters/{l['id']}/forwarding?officer_id={o['id']}").json()
    assert l["case_no"] in f["ref"] and "R. Kumar" in f["to"] and "हैंडपंप" in f["body"]
    assert "Sub-Divisional Officer, Hilsa" in c.get(f"/api/letters/{l['id']}/forwarding?lang=en").json()["sign"]
    assert c.post(f"/api/letters/{l['id']}/contacts", json={"kind": "call", "officer_id": o["id"]}).status_code == 201
    assert c.get(f"/api/letters/{l['id']}/contacts").json()[0]["officer"] == "R. Kumar"


@pytest.mark.parametrize("bad", [{"phone": "javascript:1"}, {"email": "a@b.in?bcc=x@y.in"}])
def test_bad_officer_contact_rejected(bad):
    body = {"category": "Water / Jal", "name": "XX", "designation": "JE", **bad}
    assert login("sdo.hilsa").post("/api/officers", json=body).status_code == 422


def test_same_problem_suggested_linked_and_unlinked():
    c = login("clerk.hilsa")
    a, b, other = typed(c, A), typed(c, B), typed(c, OTHER_VILLAGE)
    sug = [x["id"] for x in c.get(f"/api/letters/{b['id']}/related").json()["suggested"]]
    assert a["id"] in sug and other["id"] not in sug
    assert c.post(f"/api/letters/{b['id']}/link", json={"other_id": a["id"]}).json()["size"] == 2
    c.post(f"/api/letters/{other['id']}/link", json={"other_id": b["id"]})
    assert len(c.get(f"/api/letters/{other['id']}/related").json()["linked"]) == 2
    c.post(f"/api/letters/{a['id']}/unlink")     # a is the root of the group
    assert c.get(f"/api/letters/{a['id']}/related").json()["linked"] == []
    assert [x["id"] for x in c.get(f"/api/letters/{other['id']}/related").json()["linked"]] == [b["id"]]


def test_search_by_meaning():
    c = login("clerk.hilsa")
    a = typed(c, "ग्राम: बेलदारी में चापाकल खराब है, मरम्मत कराएं")
    road = typed(c, "ग्राम: कोरमा की सड़क में गड्ढे हैं")
    ids = [x["id"] for x in c.get("/api/search", params={"q": "पानी नहीं आ रहा"}).json()]
    assert a["id"] in ids and road["id"] not in ids
    assert a["id"] in [x["id"] for x in c.get("/api/search", params={"q": "broken handpump"}).json()]


def test_learns_from_correction_and_can_be_switched_off():
    sdo = login("sdo.hilsa")
    t = "ग्राम: तेलमर में आंगनवाड़ी केंद्र बंद रहता है, सेविका नहीं आती"
    first = typed(sdo, t)
    assert first["category"] != "Education / Shiksha"
    sdo.patch(f"/api/letters/{first['id']}", json={"category": "Education / Shiksha"})
    second = typed(sdo, t + " बच्चे परेशान हैं")
    assert second["category"] == "Education / Shiksha" and second["needs_review"]
    assert sdo.post("/api/features", json={"key": "learning", "enabled": False}).json()["learning"] is False
    assert typed(sdo, t)["category"] == first["category"]


def test_learning_stays_inside_the_office():
    hilsa, rajgir = login("sdo.hilsa"), login("sdo.rajgir")
    t = "आंगनवाड़ी केंद्र बंद रहता है, सेविका नहीं आती"
    l = typed(hilsa, t)
    hilsa.patch(f"/api/letters/{l['id']}", json={"category": "Education / Shiksha"})
    assert typed(rajgir, t)["category"] == l["category"]


def test_accuracy_counts_first_verdict_only():
    c = login("clerk.hilsa")
    assert c.get("/api/accuracy").json()["percent"] is None
    a, b = typed(c, A), typed(c, "ग्राम: कोरमा की सड़क में गड्ढे हैं")
    c.post(f"/api/letters/{a['id']}/confirm")
    c.patch(f"/api/letters/{b['id']}", json={"category": "Land / Bhumi"})
    c.post(f"/api/letters/{b['id']}/confirm")   # confirming your own fix isn't an AI win
    r = c.get("/api/accuracy").json()
    assert (r["checked"], r["right"], r["percent"]) == (2, 1, 50)


def test_phase2_tenant_isolation():
    h, r = login("sdo.hilsa"), login("sdo.rajgir")
    l, mine = typed(h, A), typed(r, A)
    o = h.post("/api/officers", json={"category": "Water / Jal", "name": "Hilsa JE", "designation": "JE"}).json()
    for path in ("related", "forwarding", "contacts"):
        assert r.get(f"/api/letters/{l['id']}/{path}").status_code == 404
    assert r.post(f"/api/letters/{l['id']}/link", json={"other_id": mine["id"]}).status_code == 404
    assert r.post(f"/api/letters/{mine['id']}/link", json={"other_id": l["id"]}).status_code == 404
    assert r.post(f"/api/letters/{mine['id']}/contacts", json={"kind": "call", "officer_id": o["id"]}).status_code == 404
    assert r.get(f"/api/letters/{mine['id']}/forwarding?officer_id={o['id']}").status_code == 404
    assert r.post(f"/api/officers/{o['id']}/remove").status_code == 404
    assert r.get("/api/officers").json() == []
    assert r.get(f"/api/letters/{mine['id']}/related").json()["suggested"] == []
    assert [x["id"] for x in r.get("/api/search", params={"q": "पानी"}).json()] == [mine["id"]]
    assert r.get(f"/api/features?office_id={l['office_id']}").status_code == 404


def test_clerk_cannot_change_switches():
    assert login("clerk.hilsa").post("/api/features", json={"key": "voice", "enabled": True}).status_code == 403


def test_rank_handles_empty():
    assert rank("", {1: "पानी"}) == [] and rank("पानी", {}) == []


def test_sorting_does_not_regress():
    from ngis.evals import CASES, run
    right, misses = run()
    assert right >= len(CASES) * 0.9, misses


@pytest.mark.parametrize("text,name", [
    ("पानी नहीं मिलता। मेरा नाम गीता देवी", "गीता देवी"),
    ("मेरा नाम मोहन यादव है, ग्राम तेलमर", "मोहन यादव"),
    ("कृपया मदद करें। — श्री रामेश्वर प्रसाद", "रामेश्वर प्रसाद"),
    ("My name is Shyam Lal. Please help", "Shyam Lal"),
    ("मैं गरीब किसान हूँ", "Unknown"),
])
def test_hindi_names_are_extracted(text, name):
    import classifier
    assert classifier._extract_name(text) == name


def test_search_drops_weak_matches():
    c = login("clerk.hilsa")
    pump = typed(c, "ग्राम: बेलदारी में चापाकल खराब है")
    power = typed(c, "ग्राम: तेलमर में ट्रांसफार्मर खराब है")
    ids = [x["id"] for x in c.get("/api/search", params={"q": "broken handpump"}).json()]
    assert pump["id"] in ids and power["id"] not in ids
