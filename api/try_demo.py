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
