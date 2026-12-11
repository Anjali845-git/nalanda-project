"""PII masking: strip personal identifiers from text before it leaves our
servers (logs, analytics, any future text-only AI call).

Image OCR has to send the photo itself, so masking can't apply there — that
call goes to the paid Gemini API, which does not train on the data.
"""
from __future__ import annotations

import re

# Order matters: longer, more specific numbers first.
_PATTERNS: list[tuple[re.Pattern, str]] = [
    # Aadhaar: 12 digits, often grouped 4-4-4 (first digit is never 0 or 1)
    (re.compile(r"(?<!\d)[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?!\d)"), "[AADHAAR]"),
    # Indian mobile, optional +91 / 0 prefix
    (re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)"), "[PHONE]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    # Ration card / account-like long numbers
    (re.compile(r"(?<!\d)\d{10,18}(?!\d)"), "[NUMBER]"),
]

# Names after common Hindi/English honorifics and self-introductions.
_NAME = re.compile(
    r"((?:श्री|श्रीमती|सुश्री|मेरा नाम|मैं|Shri|Smt\.?|Mr\.?|Mrs\.?|Ms\.?|My name is|I am)\s+)"
    r"([^\s,।.]+(?:\s+[^\s,।.]+)?)",
    re.IGNORECASE,
)


def mask(text: str | None, names: list[str] | None = None) -> str:
    if not text:
        return ""
    out = text
    for pat, repl in _PATTERNS:
        out = pat.sub(repl, out)
    out = _NAME.sub(lambda mt: mt.group(1) + "[NAME]", out)
    for n in names or []:
        if n and len(n) > 2 and n.lower() != "unknown":
            out = re.sub(re.escape(n), "[NAME]", out, flags=re.IGNORECASE)
    return out
