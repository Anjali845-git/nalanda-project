# NGIS — office website + phone camera

The new NGIS: a website for SDO offices, plus a phone camera page that sends
letter photos straight to the office computer. Lives beside the Streamlit demo
(`app.py`), which keeps working unchanged. It reuses `classifier.py`.

```
api/   FastAPI backend: logins, offices, letters, OCR worker   (Python 3.12)
web/   Astro + Tailwind 4 website, built to web/dist            (Node 24)
       web/public/c/  the phone camera page (no framework, ~36 KB, works offline)
```

## Run it locally

```bash
cd web && npm install && npm run build && cd ..
cd api && uv venv --python 3.12 .venv && uv pip install --python .venv -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m ngis.seed        # pilot offices + users; passwords → api/data/seed-credentials.txt
.venv/bin/uvicorn ngis.main:app --port 8000
```

Open http://localhost:8000. To test the phone on the same Wi-Fi, run uvicorn
with `--host 0.0.0.0` and open the site via the computer's LAN address. Phone
cameras and offline storage need **HTTPS** everywhere except `localhost`, so a
real pilot needs a proper domain with a certificate.

For website development with hot reload: run the API as above, then
`cd web && npm run dev` (it proxies `/api` to port 8000).

Tests: `cd api && .venv/bin/python -m pytest -q`

## How it works

| Piece | What it does |
|---|---|
| Offices | `state → division → district → subdivision`. SDO and clerk see their own office; a district admin sees every office below. |
| Phone linking | Desktop shows a one-time QR (15 min). The phone gets an **upload-only** token: it can send photos, never read cases. |
| Offline | The phone saves the photo in its own storage first, then uploads. Re-sends are de-duplicated by a per-photo UUID. The camera page opens from cache with no signal. |
| Reading | Background job queue in the database (`jobs` table, `FOR UPDATE SKIP LOCKED` on Postgres). Gemini returns validated structured output. With no key, or an unreadable photo, the letter waits for the clerk to type it. |
| Sorting | Local keyword classifier (`classifier.py`), so no letter text is sent out. Low-confidence results are flagged "जाँचें". Every clerk correction is saved in `corrections` for learning and accuracy checks. |
| Deadlines | Per-category target days in `ngis/sorting.py` (**placeholders: confirm with the pilot office**). |
| Live updates | Server-Sent Events from an `events` table, so it works with many servers. |
| Privacy | Photo EXIF/GPS stripped on upload; audit log of every action (no letter text); personal data erased `NGIS_RETENTION_DAYS` after a case is resolved; PII masking helper in `ngis/pii.py`. |
| Take action | Officer directory per office; editable Hindi/English forwarding letter (print or save as PDF from the browser); call, email and WhatsApp buttons. These open the person's own apps: NGIS records that contact was *started*, not whether it got through. |
| Same problem | Open letters about one issue are suggested, and a person confirms the link. Text similarity runs locally (`ngis/similar.py`): concept folding + TF-IDF, **not** neural embeddings. |
| Learning | A new letter that closely matches one the office already sorted by hand follows that decision, and is flagged for a check. No model is trained; nothing crosses offices. |
| Accuracy | `GET /api/accuracy`: share of *checked* letters sorted right first time. `python -m ngis.evals` is a 30-letter **synthetic** regression set, not real-world accuracy. |
| Translation | On request, Hindi ↔ English with Gemini (`ngis/translate.py`). Recognised names, phones and ID numbers are replaced by tokens first and restored here. Masking is pattern-based, so an unusually written name can slip through. Saved per letter; editing the letter retires the old translation. |
| Erasure | Also wipes the copies of personal text in the edit history and translations. |
| Officer replies | Draft mail to the officer (Gemini with a key, a template without; no citizen name or phone). A person sends it and marks "sent"; overdue replies show on the home page. NGIS does not read any mailbox. |
| AI limits | Per office, per day: `NGIS_AI_DAILY_READS` (300), `NGIS_AI_DAILY_TRANSLATIONS` (100), `NGIS_AI_DAILY_DRAFTS` (100). At the limit, photos wait to be typed and drafts use the template. |
| Photos without AI | A person taps the department and the photo is a case; no typing. "Read with AI" fills in the text later and keeps their choice. Over the daily limit, reading is queued for the next morning. |
| Next steps | A small tool-using agent (`ngis/agent.py`): read-only tools, at most 5 steps, falls back to plain rules without a model. |
| Rules Q&A | RAG over documents an office adds (`ngis/rules.py`): local retrieval, then an answer from those passages only, with citations. Without a model it shows the passages. Scanned PDFs have no text and are refused. |
| Local model | Set `NGIS_OLLAMA_URL` to run drafts, advice and rules answers on your own machine. Tested against Ollama's API shape only, not with a real model yet. |
| Status & statement | `/status/` for queue and server health; `/statement/` for one month's use per office, with an optional fee. |
| Office settings | Departments an office adds (anyone suggests, SDO approves) and its own target days per department. Escalation to the district. Consent records; a recorded withdrawal erases the citizen's details. Licence per office, shown as an invoice on the statement. |
| Reminders | The worker prepares a reminder draft when a reply is overdue. A person reads and sends it. Emails a person has sent are kept (masked) as tone examples for later AI drafts. |
| Sending mail | Off until `NGIS_SMTP_HOST`, `NGIS_SMTP_FROM` (and usually `NGIS_SMTP_USER`, `NGIS_SMTP_PASSWORD`) are set. SDO and admin only. Not tested against a real mail server yet. |
| AI in India | Set `NGIS_VERTEX_PROJECT` to use Vertex AI in `asia-south1` instead of an API key. `NGIS_GEMINI_STRONG_MODEL` gives hard handwriting a second try. Neither tested against Google yet. |
| Embedding search | With Gemini or Ollama configured, the worker embeds letters (masked) and search matches by meaning, on top of the word matching. Daily limit `NGIS_AI_DAILY_SEARCHES` (500). Tested with a stand-in; the match threshold is untuned. |
| Department ideas | "Ask AI for a name" proposes a new department for a letter that fits none. A person sends it on and the SDO approves. |
| Switches | Per-office features in `ngis/features.py`. Voice typing is off by default: in Chrome the audio goes to Google. |

### Server processes

Run several: `uvicorn ngis.main:app --workers 4`. Measured on an 8-core Mac
with local Postgres (made-up data, 100,000 letters, 100 offices, 50 people
clicking at once): p95 under 100 ms for every action with 4 processes, but
2–3 s with 1. The login attempt limit is counted per process.

## Tests

```bash
cd api
python -m pytest -q          # SQLite
# The same tests on Postgres with row-level security ON. Use a throwaway
# database (tables are dropped) and a normal role, not a superuser:
NGIS_TEST_DATABASE_URL=postgresql://ngis_app:…@localhost/ngis_test python -m pytest -q
python loadtest.py --help    # load test with made-up letters
```

Run the Postgres tests whenever tables or `sql/rls.sql` change: SQLite has no
row-level security, so it cannot notice a policy that blocks real work.

New tables are created on start, but there is no migration tool yet: changing an
existing table's columns needs a manual `ALTER TABLE`.

**Free test site, step by step: [ONLINE.md](ONLINE.md).**

## MCP server

`api/ngis_mcp.py` lets an MCP client (Claude Desktop, Claude Code, …) ask what is
due, late or waiting for an officer's reply. Read-only; returns case numbers,
categories and dates only. Setup is in the file's first lines.

## Production settings (env vars)

| Var | Meaning |
|---|---|
| `NGIS_DATABASE_URL` | Postgres URL (Supabase, Mumbai region). `sql/rls.sql` is applied on every start. The API refuses to start as a user that bypasses row-level security. |
| `NGIS_DB_ROLE=ngis_app` | For Supabase's standard `postgres` user: work as this plain role, in a private schema |
| `NGIS_DB_POOL` | Connections per process (default 10, may double briefly) |
| `NGIS_MEDIA_STORE=db` | Photos in the database, for hosts that wipe their disk |
| `NGIS_CLIENT_IP_HEADER` | Header holding the visitor's address, if the host provides one |
| `NGIS_FIRST_PASSWORD` | Fills an empty database with the pilot offices and logins |
| `NGIS_TEST_SITE=1` | "Sample letters only" banner |
| `NGIS_JWT_SECRET` | Long random string |
| `GEMINI_API_KEY` | Paid-tier key (the free tier may use data for training) |
| `NGIS_SECURE_COOKIES=1` | Behind HTTPS |
| `NGIS_TRUST_PROXY=1` | Only behind your own proxy, so login limits see real client IPs |
| `NGIS_INLINE_WORKER=0` | Then run `python -m ngis.worker` as its own process(es) |
| `NGIS_MEDIA_DIR` | Photo storage folder (swap in object storage for many offices) |
