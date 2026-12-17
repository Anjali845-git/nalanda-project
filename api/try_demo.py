"""Fill a throwaway database with sample letters, for trying NGIS on your own
computer. Run through "Try NGIS.command" at the top of the project.

It only ever touches api/data/try/, and starts that folder from scratch.
"""
import json
import os
import shutil
import sys
from datetime import timedelta
from pathlib import Path

API = Path(__file__).resolve().parent
TRY = Path(os.environ.get("NGIS_TRY_DIR") or API / "data" / "try")
PASSWORD = "nalanda123"   # local demo only; the server listens on this computer alone


OLDER = [  # made-up letters from earlier months, so the map and charts have something to show
    ("Hilsa", "ग्राम: कोरमा में सड़क टूटी है, गड्ढे हैं।"), ("Hilsa", "हैंडपंप खराब है, पानी नहीं आ रहा।"),
    ("Hilsa", "राशन डीलर राशन नहीं दे रहा।"), ("Chandi", "ट्रांसफार्मर जल गया है, बिजली नहीं है।"),
    ("Chandi", "वृद्धा पेंशन तीन महीने से नहीं मिली।"), ("Ekangarsarai", "सड़क पर पानी भर गया है, रास्ता बंद।"),
    ("Ekangarsarai", "हैंडपंप खराब है, गाँव में पानी नहीं।"), ("Ekangarsarai", "स्कूल में शिक्षक नहीं आते।"),
    ("Ekangarsarai", "राशन कार्ड नहीं बना।"), ("Islampur", "बिजली का खंभा गिरा है।"),
    ("Islampur", "जमीन का दाखिल खारिज नहीं हो रहा।"), ("Karai Parsurai", "मनरेगा में काम नहीं मिला।"),
    ("Parbalpur", "हैंडपंप खराब है।"), ("Tharthari", "अस्पताल में डॉक्टर नहीं हैं।"),
    ("Tharthari", "सड़क की मरम्मत करवाएँ।"),
]


VILLAGES = ["कोरमा", "बेलदारी", "तेलमर", "सोहसराय", "नूरसराय", "दीपनगर", "मोहनपुर", "सरमेरा"]


def _older_cases(db, unit, apply_text, assign_case_no) -> None:
    from ngis import models as m
    for n, (block, text) in enumerate(OLDER):
        l = m.Letter(unit_id=unit.id, source="typed")
        db.add(l)
        db.flush()
        apply_text(db, l, text)
        assign_case_no(db, l)
        l.state, l.block, l.needs_review = "ready", block, False
        l.village = VILLAGES[n % len(VILLAGES)]
        when = m.utcnow() - timedelta(days=12 + n * 11)
        l.received_at = when
        if n % 3:
            l.status, l.resolved_at = "Resolved", when + timedelta(days=6 + n % 5)
        else:
            l.due_on = m.ist_date() + timedelta(days=20 + n)


def main() -> None:
    if TRY.exists() and "--fresh" in sys.argv:
        shutil.rmtree(TRY)
    TRY.mkdir(parents=True, exist_ok=True)
    os.environ["NGIS_DATABASE_URL"] = f"sqlite:///{TRY / 'ngis.db'}"
    os.environ["NGIS_MEDIA_DIR"] = str(TRY / "media")
    os.environ["NGIS_MEDIA_STORE"] = "local"

    from sqlalchemy import select

    from ngis import models as m
    from ngis import rules, seed
    from ngis.database import init_db, session_scope
    from ngis.letters import apply_text, assign_case_no
    from ngis.storage import normalise_image, storage

    init_db()
    with session_scope() as db:
        if db.scalar(select(m.User.id).limit(1)):
            return                      # keep whatever was done last time
        seed.PRACTICE.clear()
        seed.fill(db, lambda _: PASSWORD)
        unit = db.scalar(select(m.Unit).where(m.Unit.code == "HLS"))
        sdo = db.scalar(select(m.User).where(m.User.username == "sdo.hilsa"))
        _older_cases(db, unit, apply_text, assign_case_no)   # first, so the sample letters are the newest
        samples = json.loads((API / "samples" / "letters.json").read_text())
        made = []
        for n, s in enumerate(samples):
            photo = normalise_image((API / "samples" / "letters" / s["file"]).read_bytes())
            l = m.Letter(unit_id=unit.id, source="phone", image_key=storage.put(db, unit.id, photo))
            db.add(l)
            db.flush()
            if n < 4:
                apply_text(db, l, s["text"])
            else:
                l.state = "needs_text"   # for trying the one-tap filing
            l.block = ["Hilsa", "Chandi", "Ekangarsarai", "Parbalpur", None, None][n % 6]
            made.append(l)
        officer = m.Officer(unit_id=unit.id, category="Roads / Sadak", name="नमूना अधिकारी",
                            designation="कार्यपालक अभियंता, ग्रामीण कार्य विभाग", email="sample@example.com")
        db.add(officer)
        db.flush()
        road = made[1]
        assign_case_no(db, road)
        road.status = "In Progress"
        db.add(m.Followup(unit_id=unit.id, letter_id=road.id, officer_id=officer.id, user_id=sdo.id,
                          sent_at=m.utcnow() - timedelta(days=10), expect_by=m.ist_date() - timedelta(days=3)))
        rules.add(db, unit.id, sdo.id, "नमूना परिपत्र (काल्पनिक) · Sample circular, made up", [
            "यह काल्पनिक नमूना है, असली सरकारी नियम नहीं।\n"
            "हैंडपंप: खराब हैंडपंप की शिकायत मिलने पर कनीय अभियंता तीन दिन में निरीक्षण करेंगे और सात दिन में मरम्मत कराएँगे।",
            "राशन: राशन डीलर के विरुद्ध शिकायत पर प्रखंड आपूर्ति पदाधिकारी पंद्रह दिन में जाँच कर रिपोर्ट देंगे।",
            "बिजली: ट्रांसफार्मर जलने की सूचना मिलने पर विद्युत विभाग को 72 घंटे में उसे बदलना होगा।",
        ])


if __name__ == "__main__":
    main()
