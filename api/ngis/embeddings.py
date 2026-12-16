"""Search by meaning with real embeddings, when a provider is configured.

The worker embeds letters in the background (names and numbers masked first);
a search embeds the question and compares. With no provider, at the daily
limit, or on any failure, search falls back to ngis/similar.py.
"""
from __future__ import annotations

import logging
import math
from typing import Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import gemini, pii, usage
from . import models as m
from .config import settings
from .database import session_scope
from .translate import source_hash

log = logging.getLogger("ngis")
MATCH_AT = 0.55   # starting value: tune on real letters
BATCH = 32


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class GeminiEmbedder:
    def __init__(self, model: str):
        self.client, self.name = gemini.client(timeout_ms=20_000), model

    def embed(self, texts: list[str]) -> list[list[float]]:
        from google.genai import types
        r = self.client.models.embed_content(model=self.name, contents=texts,
                                             config=types.EmbedContentConfig(output_dimensionality=768))
        return [list(e.values) for e in r.embeddings]


class OllamaEmbedder:
    def __init__(self, url: str, model: str):
        self.url, self.name = url.rstrip("/"), model

    def embed(self, texts: list[str]) -> list[list[float]]:
        r = httpx.post(f"{self.url}/api/embed", timeout=120, json={"model": self.name, "input": texts})
        r.raise_for_status()
        return r.json()["embeddings"]


_embedder: Embedder | None = None


def set_embedder(e: Embedder | None) -> None:
    """Tests swap in a fake."""
    global _embedder
    _embedder = e


def get() -> Embedder | None:
    global _embedder
    if _embedder is None:
        if settings.ollama_url:
            _embedder = OllamaEmbedder(settings.ollama_url, settings.ollama_embed_model)
        elif gemini.configured():
            _embedder = GeminiEmbedder(settings.gemini_embed_model)
    return _embedder


def index_pending() -> int:
    """Embed up to one batch of letters that are new or whose text changed. → how many."""
    e = get()
    if not e:
        return 0
    with session_scope(unit_ids=None) as db:
        todo: dict[int, list[tuple[int, str, str]]] = {}
        n = 0
        rows = db.execute(
            select(m.Letter.id, m.Letter.unit_id, m.Letter.transcription, m.Letter.complainant_name,
                   m.LetterVector.source_hash, m.LetterVector.model)
            .outerjoin(m.LetterVector, m.LetterVector.letter_id == m.Letter.id)
            .where(m.Letter.transcription.is_not(None), m.Letter.erased_at.is_(None))
            .order_by(m.Letter.id.desc()).limit(2000))
        for lid, unit, text, name, seen, model in rows:
            h = source_hash(text)
            if (seen, model) == (h, e.name):
                continue
            todo.setdefault(unit, []).append((lid, h, pii.mask(text[:4000], [name or ""])))
            n += 1
            if n >= BATCH:
                break
    done = 0
    for unit, items in todo.items():
        if not usage.take(unit, "search"):
            continue
        try:   # no database connection is held while the provider works
            vectors = e.embed([t for _, _, t in items])
        except Exception as ex:  # noqa: BLE001 — type only: messages may quote a letter
            log.error("embedding failed: %s", type(ex).__name__)
            continue
        with session_scope(unit_ids=None) as db:
            for (lid, h, _), v in zip(items, vectors):
                l = db.get(m.Letter, lid)
                if l and not l.erased_at and l.transcription and source_hash(l.transcription) == h:
                    db.merge(m.LetterVector(letter_id=lid, unit_id=unit, model=e.name, source_hash=h, vector=v))
                    done += 1
    return done


def query_vector(unit_id: int, q: str) -> list[float] | None:
    e = get()
    if not e or not usage.take(unit_id, "search"):
        return None
    try:
        return e.embed([pii.mask(q)])[0]
    except Exception as ex:  # noqa: BLE001
        log.error("query embedding failed: %s", type(ex).__name__)
        return None


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0


def nearest(db: Session, unit_ids: list[int], qv: list[float], limit: int = 30) -> list[int]:
    e = get()
    rows = db.execute(select(m.LetterVector.letter_id, m.LetterVector.vector).where(
        m.LetterVector.unit_id.in_(unit_ids), m.LetterVector.model == e.name)
        .order_by(m.LetterVector.letter_id.desc()).limit(1000)).all()
    scored = sorted(((_cosine(qv, v), i) for i, v in rows), reverse=True)
    return [i for s, i in scored if s >= MATCH_AT][:limit]
