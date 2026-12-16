"""One door for text generation, with two providers behind it.

- Gemini, when GEMINI_API_KEY is set.
- A model on your own machine through Ollama, when NGIS_OLLAMA_URL is set.
  It wins if both are set: text then never leaves the server.

No provider → `get()` returns None and every feature has a non-AI fallback.
"""
from __future__ import annotations

import logging
from typing import Protocol

import httpx

from .config import settings

log = logging.getLogger("ngis")


class Model(Protocol):
    def write(self, prompt: str) -> str: ...


class Gemini:
    def __init__(self, api_key: str, model: str):
        from google import genai
        from google.genai import types
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=20_000))
        self.model = model

    def write(self, prompt: str) -> str:
        return self.client.models.generate_content(model=self.model, contents=prompt).text or ""


class Ollama:
    def __init__(self, url: str, model: str):
        self.url, self.model = url.rstrip("/"), model

    def write(self, prompt: str) -> str:
        r = httpx.post(f"{self.url}/api/generate", timeout=120,
                       json={"model": self.model, "prompt": prompt, "stream": False})
        r.raise_for_status()
        return r.json().get("response", "")


_model: Model | None = None


def set_model(model: Model | None) -> None:
    """Tests swap in a fake."""
    global _model
    _model = model


def get() -> Model | None:
    global _model
    if _model is None:
        if settings.ollama_url:
            _model = Ollama(settings.ollama_url, settings.ollama_model)
        elif settings.gemini_api_key:
            # Short text jobs can use a cheaper model than handwriting does.
            _model = Gemini(settings.gemini_api_key, settings.gemini_text_model)
    return _model
