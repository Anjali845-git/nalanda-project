"""End-to-end check of a running site: python tests/smoke_online.py URL PASSWORD

Adds one made-up letter and one blank photo, so use it on test sites only.
"""
import io
import sys
import uuid

import httpx
from PIL import Image

base, password = sys.argv[1].rstrip("/"), sys.argv[2]
with httpx.Client(base_url=base, timeout=90) as desk, httpx.Client(base_url=base, timeout=90) as phone:
    def ok(name, r, want=200):
        print("ok  " if r.status_code == want else "FAIL", name, r.status_code)
        if r.status_code != want:
            sys.exit(r.text[:500])
        return r

    ok("site is up", desk.get("/api/health"))
    ok("login page", desk.get("/login/"))
    ok("phone page", desk.get("/c/"))
    ok("private without login", desk.get("/api/letters"), 401)
    r = ok("log in", desk.post("/api/auth/login", json={"username": "sdo.hilsa", "password": password}))
    # Secure cookies are not sent over plain http, so pass it by hand for local checks.
    desk.headers["Cookie"] = "ngis_session=" + r.cookies["ngis_session"]
    before = len(ok("practice letters", desk.get("/api/letters?view=all")).json())
    ok("typed letter", desk.post("/api/letters/typed", json={"text": "ग्राम: बेलदारी में चापाकल खराब है (जाँच)"}), 201)
    code = ok("QR code", desk.post("/api/devices/pair", json={})).json()["code"]
    token = ok("phone links", phone.post("/api/devices/claim", json={"code": code, "label": "smoke test"})).json()["token"]
    buf = io.BytesIO()
    Image.new("RGB", (800, 1000), (240, 230, 200)).save(buf, "JPEG")
    lid = ok("phone sends photo", phone.post("/api/capture", files={"file": ("a.jpg", buf.getvalue(), "image/jpeg")},
             data={"client_uuid": str(uuid.uuid4())}, headers={"Authorization": f"Bearer {token}"}), 201).json()["id"]
    assert ok("photo on the desktop", desk.get(f"/api/letters/{lid}/image")).content[:2] == b"\xff\xd8"
    assert len(desk.get("/api/letters?view=all").json()) == before + 2
print("All good.")
