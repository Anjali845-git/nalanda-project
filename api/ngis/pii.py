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
    (re.compile(r"(?<!\d)[2-9२-९]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?!\d)"), "[AADHAAR]"),
    # Indian mobile, optional +91 / 0 prefix
    (re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?[6-9६-९]\d{4}[\s-]?\d{5}(?!\d)"), "[PHONE]"),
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


# "मैं गरीब किसान हूँ" introduces a problem, not a name: stop at such words.
_NOT_NAME = set("""का की के को से ने में है हूँ हूं एक इस यह आपसे आपका आपको अपने अपनी अपना बहुत गरीब ग्राम गाँव गांव वार्ड
    किसान मजदूर विधवा विकलांग निवासी पिता पति पुत्र पत्नी और मान महोदय
    a an the from very writing facing poor old not in of to and resident unable years requesting living""".split())


def shield(text: str, names: list[str] | None = None) -> tuple[str, dict[str, str]]:
    """Reversible masking: personal details become [[P1]], [[P2]]… and the
    second value maps each token back (it never leaves this server)."""
    originals: dict[str, str] = {}

    def hide(value: str) -> str:
        for tok, v in originals.items():
            if v == value:
                return tok
        tok = f"[[P{len(originals) + 1}]]"
        originals[tok] = value
        return tok

    out = text
    for pat, _ in _PATTERNS:
        out = pat.sub(lambda mt: hide(mt.group(0)), out)
    for n in sorted(names or [], key=len, reverse=True):
        if n and len(n) > 2 and n.lower() != "unknown":
            out = re.sub(re.escape(n), lambda mt: hide(mt.group(0)), out, flags=re.IGNORECASE)

    def intro(mt: re.Match) -> str:
        words = []
        for w in mt.group(2).split():
            if w.lower() in _NOT_NAME or any(c.isdigit() for c in w):
                break
            words.append(w)
        if not words:
            return mt.group(0)
        name = " ".join(words)
        return mt.group(1) + hide(name) + mt.group(2)[len(name):]
    return _NAME.sub(intro, out), originals


def restore(text: str, originals: dict[str, str]) -> str:
    return re.sub(r"\[\[P\d+\]\]", lambda mt: originals.get(mt.group(0), mt.group(0)), text)
