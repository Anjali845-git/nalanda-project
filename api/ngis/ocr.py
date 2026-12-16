"""Reading the photographed letter.

Gemini is asked for *structured output*: it must answer in exactly the
OcrResult shape, which pydantic then validates — no fishing JSON out of
markdown. Without an API key the letter goes to `needs_text` and the clerk
types it; the rest of the pipeline is identical.
"""
from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, Field

from .config import settings


class OcrResult(BaseModel):
    transcription: str = Field(description="Full letter text exactly as written. Unclear words as [अस्पष्ट].")
    complainant_name: str | None = Field(default=None, description="Name of the person who signed, or null")
    complainant_phone: str | None = Field(default=None, description="Phone number written in the letter, or null")
    village: str | None = Field(default=None, description="Village / gram named in the letter, or null")
    block: str | None = Field(default=None, description="Block / prakhand / thana named, or null")
    letter_date: str | None = Field(default=None, description="Date written on the letter, or null")
    summary_en: str = Field(description="One plain-English sentence: what is the problem?")
    legibility: float = Field(ge=0, le=1, description="0 = unreadable, 1 = perfectly clear")


PROMPT = """You read citizen grievance letters received at a Sub-Divisional
Officer's office in Nalanda district, Bihar. Letters are usually handwritten
Hindi, sometimes English or mixed.

Rules:
- Transcribe ONLY what is written. Never add or guess. Unclear word → [अस्पष्ट].
- Keep the original language and script.
- Use null for any field the letter does not state.
- If the image is not a letter (blank, a selfie, etc.), set legibility to 0."""


class OcrEngine(Protocol):
    def read(self, jpeg: bytes) -> OcrResult: ...


class OcrUnavailable(Exception):
    """No engine configured — the clerk will type the text."""


class RetryableOcrError(Exception):
    """Quota / network trouble — try again later."""


class GeminiOcr:
    def __init__(self, api_key: str, model: str):
        from google import genai
        self._genai = genai
        self.client = genai.Client(api_key=api_key)
        self.model = model

    def read(self, jpeg: bytes) -> OcrResult:
        from google.genai import errors, types
        try:
            resp = self.client.models.generate_content(
                model=self.model,
                contents=[PROMPT, types.Part.from_bytes(data=jpeg, mime_type="image/jpeg")],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=OcrResult,
                    temperature=0,
                ),
            )
        except errors.APIError as e:
            if getattr(e, "code", None) in (429, 500, 502, 503, 504):
                raise RetryableOcrError(str(e)) from e
            raise
        if resp.parsed is not None:
            return resp.parsed if isinstance(resp.parsed, OcrResult) else OcrResult.model_validate(resp.parsed)
        return OcrResult.model_validate_json(resp.text)


_engine: OcrEngine | None = None


def get_engine() -> OcrEngine:
    global _engine
    if _engine is None:
        if not settings.gemini_api_key:
            raise OcrUnavailable()
        _engine = GeminiOcr(settings.gemini_api_key, settings.gemini_model)
    return _engine


def available() -> bool:
    return _engine is not None or bool(settings.gemini_api_key)


def set_engine(engine: OcrEngine | None) -> None:
    """Tests swap in a fake engine."""
    global _engine
    _engine = engine
