"""Search with embeddings, and AI-proposed department names."""
import httpx

from ngis import embeddings, llm
from ngis import models as m
from ngis.database import session_scope
from ngis.letters import erase_personal_data

from .conftest import login
from .test_phase2 import typed
from .test_phase3 import HINDI, Script, _limits

FLOOD = "हमारे खेत में नदी का पानी भर गया और पूरी फसल डूब गई। मेरा नाम गीता देवी, फोन 9876543210"


class FakeEmbedder:
    """Puts anything about drowning or inundation in one direction, the rest in another."""
    name = "fake"

    def __init__(self, fail=False):
        self.seen, self.fail = [], fail

    def embed(self, texts):
        if self.fail:
            raise RuntimeError("down")
        self.seen += texts
        return [[1.0, 0.0] if ("डूब" in t or "inundation" in t) else [0.0, 1.0] for t in texts]


def test_finds_a_letter_that_shares_no_words_with_the_question():
    c = login("clerk.hilsa")
    l = typed(c, FLOOD)
    assert c.get("/api/search?q=inundation").json() == []          # word matching can't
    embeddings.set_embedder(FakeEmbedder())
    assert embeddings.index_pending() == 1
    assert [x["id"] for x in c.get("/api/search?q=inundation").json()] == [l["id"]]


def test_names_and_numbers_are_masked_before_embedding():
    e = FakeEmbedder()
    embeddings.set_embedder(e)
    typed(login("clerk.hilsa"), FLOOD)
    embeddings.index_pending()
    assert "गीता" not in e.seen[0] and "9876543210" not in e.seen[0]


def test_indexes_once_and_again_after_the_text_changes():
    embeddings.set_embedder(FakeEmbedder())
    c = login("clerk.hilsa")
    l = typed(c, FLOOD)
    assert embeddings.index_pending() == 1 and embeddings.index_pending() == 0
    c.patch(f"/api/letters/{l['id']}", json={"transcription": FLOOD + " कृपया मदद करें"})
    assert embeddings.index_pending() == 1


def test_other_offices_get_nothing():
    embeddings.set_embedder(FakeEmbedder())
    typed(login("clerk.hilsa"), FLOOD)
    embeddings.index_pending()
    assert login("sdo.rajgir").get("/api/search?q=inundation").json() == []


def test_provider_down_or_limit_reached_still_searches_by_words(monkeypatch):
    c = login("clerk.hilsa")
    l = typed(c, HINDI)
    embeddings.set_embedder(FakeEmbedder(fail=True))
    assert l["id"] in [x["id"] for x in c.get("/api/search?q=हैंडपंप खराब").json()]
    e = FakeEmbedder()
    embeddings.set_embedder(e)
    _limits(monkeypatch, search=0)
    assert l["id"] in [x["id"] for x in c.get("/api/search?q=हैंडपंप खराब").json()]
    assert e.seen == []


def test_erasure_deletes_the_embedding():
    embeddings.set_embedder(FakeEmbedder())
    l = typed(login("clerk.hilsa"), FLOOD)
    embeddings.index_pending()
    with session_scope() as db:
        erase_personal_data(db, db.get(m.Letter, l["id"]))
    with session_scope() as db:
        assert db.get(m.LetterVector, l["id"]) is None


def test_ollama_embedder_speaks_its_api(monkeypatch):
    seen = {}

    def post(url, **kw):
        seen.update(url=url, **kw["json"])
        return httpx.Response(200, json={"embeddings": [[0.5]]}, request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx, "post", post)
    assert embeddings.OllamaEmbedder("http://localhost:11434", "bge-m3").embed(["x"]) == [[0.5]]
    assert seen == {"url": "http://localhost:11434/api/embed", "model": "bge-m3", "input": ["x"]}


# ------------------------------------------------------------ department names
def _idea(c, i):
    return c.post(f"/api/letters/{i}/department-idea")


def test_ai_proposes_a_name_and_saves_nothing():
    s = Script("बाढ़ राहत")
    llm.set_model(s)
    c = login("sdo.hilsa")
    r = _idea(c, typed(c, FLOOD)["id"])
    assert r.json() == {"name": "बाढ़ राहत"}
    assert "गीता" not in s.prompts[0] and "9876543210" not in s.prompts[0]
    assert c.get("/api/category-suggestions").json() == []


def test_unusable_answers_are_dropped():
    c = login("clerk.hilsa")
    i = typed(c, FLOOD)["id"]
    for reply in ("NONE", "Water / Jal", "यह एक बहुत लंबा जवाब है जो नाम नहीं हो सकता", "9876543210", ""):
        llm.set_model(Script(reply))
        assert _idea(c, i).json() == {"name": None}, reply


def test_says_so_without_ai():
    c = login("clerk.hilsa")
    assert _idea(c, typed(c, FLOOD)["id"]).status_code == 503


def test_idea_is_private_to_the_office():
    llm.set_model(Script("बाढ़ राहत"))
    i = typed(login("clerk.hilsa"), FLOOD)["id"]
    assert _idea(login("sdo.rajgir"), i).status_code == 404
