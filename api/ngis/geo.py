"""The seven blocks of Hilsa subdivision, and turning what a letter says into one of them."""
from __future__ import annotations

HILSA_BLOCKS = ["Hilsa", "Chandi", "Ekangarsarai", "Islampur", "Karai Parsurai", "Parbalpur", "Tharthari"]

_ALIASES = {
    "hilsa": "Hilsa", "हिलसा": "Hilsa",
    "chandi": "Chandi", "चंडी": "Chandi", "चण्डी": "Chandi",
    "ekangarsarai": "Ekangarsarai", "ekangar sarai": "Ekangarsarai", "एकंगरसराय": "Ekangarsarai", "एकंगरसराय": "Ekangarsarai",
    "islampur": "Islampur", "इस्लामपुर": "Islampur",
    "karai parsurai": "Karai Parsurai", "karaiparsurai": "Karai Parsurai", "करायपरसुराय": "Karai Parsurai", "कराय परसुराय": "Karai Parsurai",
    "parbalpur": "Parbalpur", "parwalpur": "Parbalpur", "परबलपुर": "Parbalpur",
    "tharthari": "Tharthari", "थरथरी": "Tharthari",
}


def canonical_block(text: str | None) -> str | None:
    """'हिलसा प्रखंड', 'Hilsa block' → 'Hilsa'; anything we don't know → None."""
    if not text:
        return None
    t = text.lower()
    for junk in ("प्रखंड", "प्रखण्ड", "block", "(", ")", ".", ","):
        t = t.replace(junk, " ")
    t = " ".join(t.split())
    if t in _ALIASES:
        return _ALIASES[t]
    for alias, name in _ALIASES.items():   # "Hilsa, Nalanda" and similar
        if alias in t:
            return name
    return None
