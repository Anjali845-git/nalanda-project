"""Text similarity for Hindi/English letters, computed entirely on our server.

Not a neural embedding: words are folded into shared concepts ("handpump",
"हैंडपंप", "पानी" → water), then compared by rarity-weighted overlap. It catches
what offices need (same problem, different words) without sending letters out
or shipping a model. `rank` is the one function to replace with real
embeddings later.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

CONCEPTS = {
    "water": "पानी जल नल पेयजल हैंडपंप हैंडपम्प चापाकल बोरिंग पाइप water handpump tap pump pipe borewell",
    "power": "बिजली ट्रांसफार्मर ट्रांसफॉर्मर लाइट करंट electricity transformer power light current bijli",
    "road": "सड़क रास्ता गड्ढे गड्ढा पुल road pothole potholes bridge sadak",
    "ration": "राशन अनाज चावल गेहूं डीलर ration grain rice wheat pds dealer",
    "pension": "पेंशन वृद्धावस्था विधवा pension widow",
    "school": "स्कूल विद्यालय शिक्षक पढ़ाई छात्रवृत्ति school teacher scholarship",
    "health": "अस्पताल डॉक्टर दवा दवाई इलाज स्वास्थ्य hospital doctor medicine clinic",
    "land": "जमीन भूमि दाखिल खारिज जमाबंदी अतिक्रमण land mutation encroachment plot",
    "work": "मनरेगा मजदूरी जॉब रोजगार mgnrega wages job",
    "broken": "खराब टूटा टूटी टूट जला जल_गया बंद ठप broken damaged burnt defunct",
}
STOP = set("""सेवा में श्री श्रीमान श्रीमती महोदय महाशय अनुमंडल पदाधिकारी साहब कृपया निवेदन है हैं हो था थी
का की के को से पर और या यह वह इस उस हम हमारे हमारा मेरा मेरी मेरे नाम ग्राम गाँव गांव एक भी तो ही कर करें कराएं
रहा रही रहे गया गई नहीं बहुत तक लिए साथ दिन महीने महीनों sir madam respected dear the a an of to in is are was
has have not no my our we i and for from please kindly name village sdo it this that with on since""".split())


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFD", (text or "").lower()).replace("़", "")  # drop nukta
    return unicodedata.normalize("NFC", t).replace("ँ", "ं")


_FOLD = {_norm(w): c for c, ws in CONCEPTS.items() for w in ws.split()}
_STOP = {_norm(w) for w in STOP}


def tokens(text: str) -> Counter:
    words = [w for w in re.findall(r"[a-z0-9ऀ-ॣ०-ॿ]+", _norm(text)) if len(w) > 1]
    return Counter(f"#{_FOLD[w]}" if w in _FOLD else w for w in words if w not in _STOP)


def rank(query: str, docs: dict[int, str]) -> list[tuple[int, float]]:
    """(id, 0–1 score), best first. Zero-score documents are dropped."""
    q, bags = tokens(query), {i: tokens(t) for i, t in docs.items()}
    n = len(bags) + 1
    df = Counter(t for b in [q, *bags.values()] for t in b)
    idf = {t: 1 + math.log((1 + n) / (1 + c)) for t, c in df.items()}

    def vec(b: Counter) -> dict[str, float]:
        v = {t: (1 + math.log(c)) * idf[t] for t, c in b.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    qv, out = vec(q), []
    for i, b in bags.items():
        dv = vec(b)
        score = sum(x * dv.get(t, 0.0) for t, x in qv.items())
        if score > 0:
            out.append((i, round(score, 3)))
    return sorted(out, key=lambda r: -r[1])
