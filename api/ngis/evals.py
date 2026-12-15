"""Offline check of sorting:  python -m ngis.evals

SYNTHETIC letters written by hand for development. This catches regressions;
it is not the product's real-world accuracy. That number comes from clerks'
checks (GET /api/accuracy) once real letters arrive.
"""
from __future__ import annotations

from .sorting import sort_letter

W, R, P, L, H, E, S, N, O = ("Water / Jal", "Roads / Sadak", "Ration / PDS", "Land / Bhumi", "Health / Swasthya",
                             "Electricity / Bijli", "Education / Shiksha", "MGNREGA / Rozgar", "Pension / Samajik Suraksha")
CASES = [
    ("वार्ड 3 का चापाकल दो महीने से खराब है, पीने के लिए दूर जाना पड़ता है", W),
    ("नल जल योजना का पाइप फट गया, पानी सड़क पर बह रहा है", W),
    ("The handpump near the school is broken and there is no drinking water", W),
    ("हमारे टोले में गंदा पानी आ रहा है, बच्चे बीमार हैं", W),
    ("गाँव की सड़क में बड़े गड्ढे हैं, बरसात में चलना मुश्किल है", R),
    ("पुल टूट गया है, अस्पताल जाने का रास्ता बंद है", R),
    ("The road to our village is full of potholes", R),
    ("पक्की सड़क का निर्माण अधूरा छोड़ दिया गया", R),
    ("डीलर राशन नहीं देता, राशन कार्ड होने पर भी अनाज नहीं मिला", P),
    ("My ration card was cancelled without notice, no rice for 2 months", P),
    ("उचित मूल्य दुकान पर कम चावल तौला जाता है", P),
    ("मेरी जमीन का दाखिल खारिज छह महीने से लंबित है", L),
    ("पड़ोसी ने मेरी ज़मीन पर कब्ज़ा कर लिया है", L),
    ("Mutation of my plot is pending at the circle office", L),
    ("सरकारी रास्ते की भूमि पर अतिक्रमण हटवाएं", L),
    ("प्राथमिक स्वास्थ्य केंद्र में डॉक्टर नहीं रहते", H),
    ("अस्पताल में दवाई नहीं मिलती, बाहर से खरीदनी पड़ती है", H),
    ("No ambulance came when my wife was in labour", H),
    ("ट्रांसफार्मर जल गया है, दस दिन से बिजली नहीं है", E),
    ("बिजली का बिल बहुत ज्यादा आया है, मीटर खराब है", E),
    ("The electricity wire is hanging low over the road", E),
    ("स्कूल में शिक्षक नहीं आते, पढ़ाई बंद है", S),
    ("मेरी बेटी की छात्रवृत्ति का भुगतान नहीं हुआ", S),
    ("Mid day meal is not served in our school", S),
    ("मनरेगा में काम किया पर मजदूरी नहीं मिली", N),
    ("जॉब कार्ड बनाने के लिए पैसे मांगे जा रहे हैं", N),
    ("My MGNREGA wages are pending for three months", N),
    ("वृद्धावस्था पेंशन चार महीने से नहीं आई", O),
    ("विधवा पेंशन का आवेदन स्वीकृत नहीं हो रहा", O),
    ("My old age pension has stopped", O),
]


def run() -> tuple[int, list[tuple[str, str, str]]]:
    misses = [(t, want, got) for t, want in CASES if (got := sort_letter(t)["category"]) != want]
    return len(CASES) - len(misses), misses


if __name__ == "__main__":
    right, misses = run()
    print(f"sorting: {right}/{len(CASES)} correct on synthetic letters")
    for t, want, got in misses:
        print(f"  ✗ wanted {want:28} got {got:28} {t}")
