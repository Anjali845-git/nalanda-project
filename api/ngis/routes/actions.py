"""Phase 2: acting on a case — officers, forwarding letters, calls, grouping
letters about one problem, search by meaning, accuracy, feature switches."""
from __future__ import annotations

import logging
import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import embeddings, features, learn, translate, usage
from .. import models as m
from ..database import apply_tenant_scope
from ..deps import Principal, audit, current_principal, emit, ensure_visible, get_db, require_role
from ..similar import rank
from ..sorting import CATEGORIES
from .letters import _get_visible, current_translation, letter_out

router = APIRouter(prefix="/api", tags=["actions"])
log = logging.getLogger("ngis")

DUPLICATE_AT = 0.28
DUPLICATE_AT_OTHER_PLACE = 0.6   # no matching village: demand near-identical text
SEARCH_AT = 0.12
MAX_CANDIDATES = 1000


# ---------------------------------------------------------------- officers
class OfficerIn(BaseModel):
    category: str
    name: str = Field(min_length=2, max_length=120)
    designation: str = Field(min_length=2, max_length=160)
    phone: str | None = None
    email: str | None = None
    office_id: int | None = None


def _officer(o: m.Officer) -> dict:
    return {"id": o.id, "category": o.category, "name": o.name, "designation": o.designation,
            "phone": o.phone, "email": o.email, "office_id": o.unit_id}


@router.get("/officers")
def officers(p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    return [_officer(o) for o in db.scalars(select(m.Officer).where(
        m.Officer.unit_id.in_(p.unit_ids), m.Officer.active.is_(True)).order_by(m.Officer.category, m.Officer.name))]


@router.post("/officers", status_code=201)
def add_officer(body: OfficerIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    unit_id = body.office_id or p.user.unit_id
    ensure_visible(p, unit_id)
    if body.category not in CATEGORIES and not db.scalar(select(m.CustomCategory.id).where(
            m.CustomCategory.unit_id == unit_id, m.CustomCategory.name == body.category, m.CustomCategory.approved.is_(True))):
        raise HTTPException(422, "Unknown category")
    phone = re.sub(r"[\s()-]", "", body.phone or "") or None
    if phone and not re.fullmatch(r"\+?\d{3,15}", phone):
        raise HTTPException(422, "फ़ोन नंबर ठीक नहीं है · Check the phone number")
    email = (body.email or "").strip() or None
    if email and not re.fullmatch(r"[^@\s?&]+@[^@\s?&]+\.[^@\s?&]+", email):
        raise HTTPException(422, "ईमेल ठीक नहीं है · Check the email")
    o = m.Officer(unit_id=unit_id, category=body.category, name=body.name.strip(),
                  designation=body.designation.strip(), phone=phone, email=email)
    db.add(o)
    db.flush()
    audit(db, "officer.added", unit_id=unit_id, user_id=p.user.id, target=str(o.id))
    return _officer(o)


@router.post("/officers/{officer_id}/remove")
def remove_officer(officer_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    o = db.get(m.Officer, officer_id)
    if not o:
        raise HTTPException(404, "Not found")
    ensure_visible(p, o.unit_id)
    o.active = False   # kept, so old contact history still makes sense
    audit(db, "officer.removed", unit_id=o.unit_id, user_id=p.user.id, target=str(o.id))
    return {"ok": True}


# ---------------------------------------------------------------- forwarding
def _forwarding_text(l: m.Letter, unit: m.Unit, o: m.Officer | None, lang: str,
                     translated: str | None = None) -> dict:
    today = f"{m.ist_date():%d/%m/%Y}"
    got = f"{m.ist_date(l.received_at):%d/%m/%Y}"
    due = f"{l.due_on:%d/%m/%Y}" if l.due_on else "—"
    to = [o.name, o.designation] if o else [l.department or ""]
    gist = (translated or l.transcription or "").strip()
    gist = gist[:900] + ("…" if len(gist) > 900 else "")
    if lang == "en":
        return {"office": f"Office of the Sub-Divisional Officer, {unit.name}", "gov": "Government of Bihar",
                "ref": f"Ref: {l.case_no}", "date": f"Date: {today}", "to": ["To,", *to],
                "subject": f"Subject: Redressal of grievance {l.case_no}",
                "body": "Sir/Madam,\n\n"
                        f"A grievance from {l.complainant_name or 'the applicant'} (village {l.village or '—'}, "
                        f"block {l.block or '—'}), received on {got}, is forwarded for necessary action.\n\n"
                        f"Grievance:\n{gist if translated else l.summary_en or gist}\n\n"
                        f"Please take action as per rules by {due} and inform this office of the action taken.",
                "sign": ["Yours faithfully,", "", f"Sub-Divisional Officer, {unit.name}"]}
    hi = unit.name_hi or unit.name
    return {"office": f"अनुमंडल कार्यालय, {hi}", "gov": "बिहार सरकार",
            "ref": f"पत्रांक: {l.case_no}", "date": f"दिनांक: {today}", "to": ["सेवा में,", *to],
            "subject": f"विषय: शिकायत संख्या {l.case_no} के निष्पादन के संबंध में",
            "body": "महोदय/महोदया,\n\n"
                    f"उपर्युक्त विषय के संबंध में {l.complainant_name or 'आवेदक'} (ग्राम {l.village or '—'}, "
                    f"प्रखंड {l.block or '—'}) से दिनांक {got} को प्राप्त शिकायत आवश्यक कार्रवाई हेतु अग्रेषित की जाती है।\n\n"
                    f"शिकायत:\n{gist}\n\n"
                    f"कृपया दिनांक {due} तक नियमानुसार कार्रवाई सुनिश्चित करें एवं की गई कार्रवाई से इस कार्यालय को अवगत कराएँ।",
            "sign": ["भवदीय,", "", f"अनुमंडल पदाधिकारी, {hi}"]}


@router.get("/letters/{letter_id}/forwarding")
def forwarding(letter_id: int, lang: str = Query("hi", pattern="^(hi|en)$"), officer_id: int | None = None,
               p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    l = _get_visible(db, p, letter_id)
    if l.state != "ready" or l.erased_at:
        raise HTTPException(409, "यह पत्र अभी तैयार नहीं है · This letter isn't ready")
    o = db.get(m.Officer, officer_id) if officer_id else None
    if officer_id and (not o or o.unit_id != l.unit_id):
        raise HTTPException(404, "Not found")
    # Uses a translation only if someone already asked for one on the case page.
    t = current_translation(db, l, lang) if features.enabled(db, l.unit_id, "translate") else None
    return {**_forwarding_text(l, db.get(m.Unit, l.unit_id), o, lang, t["text"] if t else None),
            "ai_translated": bool(t)}


# ---------------------------------------------------------------- translation
class TranslateIn(BaseModel):
    lang: str | None = Field(None, pattern="^(hi|en)$")   # default: the other language


@router.post("/letters/{letter_id}/translate")
def translate_letter(letter_id: int, body: TranslateIn, p: Principal = Depends(current_principal),
                     db: Session = Depends(get_db, scope="function")):
    l = _get_visible(db, p, letter_id)
    if l.state != "ready" or l.erased_at or not l.transcription:
        raise HTTPException(409, "यह पत्र अभी तैयार नहीं है · This letter isn't ready")
    if not features.enabled(db, l.unit_id, "translate"):
        raise HTTPException(403, "अनुवाद बंद है · Translation is switched off")
    text, unit_id = l.transcription, l.unit_id
    lang = body.lang or ("en" if translate.is_hindi(text) else "hi")
    if saved := current_translation(db, l, lang):
        return saved
    if not translate.available():
        raise HTTPException(503, "अनुवाद अभी चालू नहीं है · Translation isn't set up yet")
    # Don't hold a database connection while waiting for the AI.
    db.commit()
    if not usage.take(unit_id, "translate"):
        raise HTTPException(429, "आज की अनुवाद सीमा पूरी हो गई, कल फिर करें · Today's translation limit is used up")
    try:
        out, complete = translate.translate(text, lang, [l.complainant_name or ""])
    except translate.TranslateBusy:
        raise HTTPException(503, "AI अभी व्यस्त है, थोड़ी देर बाद कोशिश करें · Busy, please try again")
    except Exception as e:  # noqa: BLE001 — log the type only: messages may quote the letter
        log.error("translation failed for letter %s: %s", letter_id, type(e).__name__)
        raise HTTPException(502, "अनुवाद नहीं हो पाया · Translation failed")
    apply_tenant_scope(db, p.unit_ids)   # the commit above ended the scoped transaction
    db.refresh(l)
    if l.erased_at:
        raise HTTPException(409, "This case's personal data was erased under the retention policy")
    db.merge(m.Translation(letter_id=letter_id, lang=lang, unit_id=unit_id, text=out, complete=complete,
                           source_hash=translate.source_hash(text), at=m.utcnow()))
    audit(db, "letter.translated", unit_id=unit_id, user_id=p.user.id, target=l.case_no, detail={"lang": lang})
    return {"lang": lang, "text": out, "complete": complete}


class ContactIn(BaseModel):
    kind: str = Field(pattern="^(call|print|whatsapp|email)$")
    officer_id: int | None = None


@router.post("/letters/{letter_id}/contacts", status_code=201)
def log_contact(letter_id: int, body: ContactIn, p: Principal = Depends(current_principal),
                db: Session = Depends(get_db, scope="function")):
    l = _get_visible(db, p, letter_id)
    if body.officer_id:
        o = db.get(m.Officer, body.officer_id)
        if not o or o.unit_id != l.unit_id:
            raise HTTPException(404, "Not found")
    db.add(m.Contact(unit_id=l.unit_id, letter_id=l.id, officer_id=body.officer_id,
                     user_id=p.user.id, kind=body.kind))
    audit(db, f"contact.{body.kind}", unit_id=l.unit_id, user_id=p.user.id, target=l.case_no)
    return {"ok": True}


@router.get("/letters/{letter_id}/contacts")
def contacts(letter_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    l = _get_visible(db, p, letter_id)
    rows = db.execute(select(m.Contact, m.Officer.name, m.User.name)
                      .outerjoin(m.Officer, m.Officer.id == m.Contact.officer_id)
                      .join(m.User, m.User.id == m.Contact.user_id)
                      .where(m.Contact.letter_id == l.id).order_by(m.Contact.id.desc()).limit(30)).all()
    return [{"kind": c.kind, "officer": on, "by": un, "at": c.at} for c, on, un in rows]


# ---------------------------------------------------------------- same problem
def _root(db: Session, letter_id: int) -> int:
    link = db.get(m.IssueLink, letter_id)
    return link.root_id if link else letter_id


def _group(db: Session, letter_id: int) -> set[int]:
    root = _root(db, letter_id)
    return {root, *db.scalars(select(m.IssueLink.letter_id).where(m.IssueLink.root_id == root))}


@router.get("/letters/{letter_id}/related")
def related(letter_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    """`linked`: confirmed same problem. `suggested`: looks the same."""
    l = _get_visible(db, p, letter_id)
    group = _group(db, l.id) - {l.id}
    linked = [letter_out(x) for x in db.scalars(select(m.Letter).where(m.Letter.id.in_(group)))]
    suggested = []
    if l.transcription and features.enabled(db, l.unit_id, "duplicates"):
        rows = {x.id: x for x in db.scalars(select(m.Letter).where(
            m.Letter.unit_id == l.unit_id, m.Letter.id != l.id, m.Letter.id.not_in(group),
            m.Letter.state == "ready", m.Letter.status != "Resolved", m.Letter.category == l.category,
            m.Letter.transcription.is_not(None), m.Letter.received_at >= m.utcnow() - timedelta(days=90))
            .order_by(m.Letter.id.desc()).limit(MAX_CANDIDATES))}
        for i, score in rank(l.transcription, {k: v.transcription for k, v in rows.items()}):
            same_place = bool(l.village and rows[i].village and l.village.lower() == rows[i].village.lower())
            if score >= (DUPLICATE_AT if same_place else DUPLICATE_AT_OTHER_PLACE):
                suggested.append({**letter_out(rows[i]), "score": score})
    return {"linked": linked, "suggested": suggested[:5]}


class LinkIn(BaseModel):
    other_id: int


@router.post("/letters/{letter_id}/link")
def link(letter_id: int, body: LinkIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    a, b = _get_visible(db, p, letter_id), _get_visible(db, p, body.other_id)
    if a.unit_id != b.unit_id or a.id == b.id:
        raise HTTPException(422, "Can't link these two letters")
    merged = _group(db, a.id) | _group(db, b.id)
    root = min(merged)
    for i in merged:
        row = db.get(m.IssueLink, i)
        if i == root:
            if row:
                db.delete(row)
        elif row:
            row.root_id = root
        else:
            db.add(m.IssueLink(letter_id=i, root_id=root, unit_id=a.unit_id, linked_by=p.user.id))
    audit(db, "letter.linked", unit_id=a.unit_id, user_id=p.user.id, target=a.case_no, detail={"other": b.case_no})
    for i in (a.id, b.id):
        emit(db, a.unit_id, "letter.updated", i)
    return {"ok": True, "size": len(merged)}


@router.post("/letters/{letter_id}/unlink")
def unlink(letter_id: int, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    l = _get_visible(db, p, letter_id)
    rest = _group(db, l.id) - {l.id}
    row = db.get(m.IssueLink, l.id)
    if row:
        db.delete(row)
    elif rest:  # removing the root: the next-oldest letter takes its place
        new_root = min(rest)
        for i in rest:
            r = db.get(m.IssueLink, i)
            if i == new_root:
                db.delete(r)
            else:
                r.root_id = new_root
    audit(db, "letter.unlinked", unit_id=l.unit_id, user_id=p.user.id, target=l.case_no)
    emit(db, l.unit_id, "letter.updated", l.id)
    return {"ok": True}


# ---------------------------------------------------------------- search, quality
@router.get("/search")
def search(q: str = Query(min_length=2, max_length=200), p: Principal = Depends(current_principal),
           db: Session = Depends(get_db, scope="function")):
    """Search by meaning over the newest letters. Exact name / case-number
    search stays in GET /letters?q=."""
    # Compare on the text alone; load whole letters only for the results.
    docs = {i: f"{t} {s or ''} {v or ''}" for i, t, s, v in db.execute(
        select(m.Letter.id, m.Letter.transcription, m.Letter.summary_en, m.Letter.village)
        .where(m.Letter.unit_id.in_(p.unit_ids), m.Letter.transcription.is_not(None))
        .order_by(m.Letter.id.desc()).limit(MAX_CANDIDATES))}
    hits = rank(q, docs)
    # Drop weak matches relative to the best one: "broken handpump" should not
    # list burnt transformers just because both are broken.
    floor = max(SEARCH_AT, hits[0][1] * 0.5) if hits else 0
    best = [i for i, s in hits if s >= floor][:30]
    unit_id = p.user.unit_id
    db.commit()   # don't hold a database connection while the query is embedded
    qv = embeddings.query_vector(unit_id, q)
    apply_tenant_scope(db, p.unit_ids)
    if qv:   # meaning first, then whatever the word match found besides
        best = list(dict.fromkeys([*embeddings.nearest(db, p.unit_ids, qv), *best]))[:30]
    rows = {x.id: x for x in db.scalars(select(m.Letter).where(m.Letter.id.in_(best)))}
    return [letter_out(rows[i]) for i in best if i in rows]


@router.get("/accuracy")
def accuracy(p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    return learn.accuracy(db, p.unit_ids)


@router.get("/ai-usage")
def ai_usage(p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    return usage.today(db, p.unit_ids, p.user.unit_id)


# ---------------------------------------------------------------- switches
class FlagIn(BaseModel):
    key: str
    enabled: bool
    office_id: int | None = None


@router.get("/features")
def get_features(office_id: int | None = None, p: Principal = Depends(current_principal), db: Session = Depends(get_db, scope="function")):
    unit_id = office_id or p.user.unit_id
    ensure_visible(p, unit_id)
    return features.for_unit(db, unit_id)


@router.post("/features")
def set_feature(body: FlagIn, p: Principal = Depends(require_role("admin", "sdo")), db: Session = Depends(get_db, scope="function")):
    unit_id = body.office_id or p.user.unit_id
    ensure_visible(p, unit_id)
    if body.key not in features.DEFAULTS:
        raise HTTPException(422, "Unknown feature")
    db.merge(m.FeatureFlag(unit_id=unit_id, key=body.key, enabled=body.enabled))
    audit(db, "feature.changed", unit_id=unit_id, user_id=p.user.id, target=body.key, detail={"enabled": body.enabled})
    db.flush()
    return features.for_unit(db, unit_id)
