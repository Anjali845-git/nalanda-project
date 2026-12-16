"""One place that decides how we reach Gemini.

- NGIS_VERTEX_PROJECT set: Vertex AI in NGIS_VERTEX_LOCATION (default Mumbai),
  so letters are processed in India. Uses the server's Google credentials.
- Otherwise GEMINI_API_KEY: the standard Gemini API (fine for sample letters).
"""
from __future__ import annotations

from .config import settings


def configured() -> bool:
    return bool(settings.vertex_project or settings.gemini_api_key)


def client(timeout_ms: int = 60_000):
    from google import genai
    from google.genai import types
    opts = types.HttpOptions(timeout=timeout_ms)
    if settings.vertex_project:
        return genai.Client(vertexai=True, project=settings.vertex_project,
                            location=settings.vertex_location, http_options=opts)
    return genai.Client(api_key=settings.gemini_api_key, http_options=opts)
