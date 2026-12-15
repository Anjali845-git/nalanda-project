"""Create the pilot office tree, users and a few practice letters.

    python -m ngis.seed

Passwords are generated randomly and written to data/seed-credentials.txt
(gitignored), never printed. Safe to run twice: it skips what exists.
"""
from __future__ import annotations

import secrets

from sqlalchemy import select
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from . import models as m
from .config import API_DIR
from .database import SETUP_LOCK, init_db, is_postgres, session_scope
from .letters import apply_text
from .security import hash_password

TREE = [
    # (code, kind, name, name_hi, parent_code)
    ("BR", "state", "Bihar", "बिहार", None),
    ("PTD", "division", "Patna Division", "पटना प्रमंडल", "BR"),
    ("NLD", "district", "Nalanda", "नालंदा", "PTD"),
    ("HLS", "subdivision", "Hilsa", "हिलसा", "NLD"),
    ("RJG", "subdivision", "Rajgir", "राजगीर", "NLD"),
    ("BSF", "subdivision", "Biharsharif", "बिहारशरीफ", "NLD"),
]

USERS = [
    # (username, role, name, office code)
    ("dm.nalanda", "admin", "District Admin", "NLD"),
    ("sdo.hilsa", "sdo", "SDO Hilsa", "HLS"),
    ("clerk.hilsa", "clerk", "Clerk Hilsa", "HLS"),
    ("sdo.rajgir", "sdo", "SDO Rajgir", "RJG"),
    ("clerk.rajgir", "clerk", "Clerk Rajgir", "RJG"),
    ("sdo.biharsharif", "sdo", "SDO Biharsharif", "BSF"),
]

PRACTICE = [
    "सेवा में, अनुमंडल पदाधिकारी, हिलसा। ग्राम: बेलदारी के वार्ड 4 में हैंडपंप दो महीने से खराब है, "
    "पानी नहीं आ रहा। गंदा पानी पीने से बच्चे बीमार हैं। कृपया जल्द मरम्मत कराएं। — श्री रामेश्वर प्रसाद",
    "सेवा में, SDO साहब। हमारे गाँव: कोरमा की सड़क में बड़े गड्ढे हैं, बरसात में रास्ता बंद हो जाता है। "
    "पिछले हफ्ते दुर्घटना भी हुई। — मेरा नाम सुनीता देवी",
    "Respected Sir, my old age pension has not come for 4 months. I am 72 years old. "
    "Village: Chandi. Kindly help. — My name is Shyam Lal",
    "सेवा में, राशन दुकान वाला दो महीने से अनाज नहीं दे रहा, राशन कार्ड होते हुए भी। ग्राम: परबलपुर।",
    "महोदय, हमारे टोले में ट्रांसफार्मर जल गया है, 10 दिन से बिजली नहीं है। ग्राम: तेलमर, हिलसा।",
]


def fill(db: Session, password_for) -> list[str]:
    """Add whatever is missing. Returns 'username role password' lines."""
    creds: list[str] = []
    units: dict[str, m.Unit] = {u.code: u for u in db.scalars(select(m.Unit))}
    for code, kind, name, name_hi, parent in TREE:
        if code not in units:
            u = m.Unit(code=code, kind=kind, name=name, name_hi=name_hi,
                       parent_id=units[parent].id if parent else None)
            db.add(u)
            db.flush()
            units[code] = u
    for username, role, name, code in USERS:
        if db.scalar(select(m.User).where(m.User.username == username)):
            continue
        pw = password_for(username)
        db.add(m.User(username=username, role=role, name=name, unit_id=units[code].id,
                      password_hash=hash_password(pw)))
        creds.append(f"{username:18} {role:6} {pw}")
    hls = units["HLS"]
    if not db.scalar(select(m.Letter).where(m.Letter.unit_id == hls.id)):
        for text in PRACTICE:
            letter = m.Letter(unit_id=hls.id, source="typed")
            db.add(letter)
            db.flush()
            apply_text(db, letter, text)
    return creds


def first_start(password: str) -> None:
    """Hosted test site: fill an empty database once. Never touches one that
    already has users, so changing the setting later resets nobody's login."""
    if len(password) < 12:
        raise RuntimeError("NGIS_FIRST_PASSWORD must have at least 12 characters")
    with session_scope(unit_ids=None) as db:
        if is_postgres():
            db.execute(sql_text("SELECT pg_advisory_xact_lock(:k)"), {"k": SETUP_LOCK})
        if db.scalar(select(m.User.id).limit(1)) is None:
            fill(db, lambda _: password)


def main() -> None:
    init_db()
    with session_scope(unit_ids=None) as db:
        creds = fill(db, lambda _: secrets.token_urlsafe(9))

    if creds:
        path = API_DIR / "data" / "seed-credentials.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write("\n".join(creds) + "\n")
        path.chmod(0o600)
        print(f"Created {len(creds)} users. Passwords are in {path}")
    else:
        print("Nothing to do — already seeded.")


if __name__ == "__main__":
    main()
