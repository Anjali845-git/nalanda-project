#!/bin/bash
# Double-click this file to try NGIS on your Mac. Close the window to stop it.
cd "$(dirname "$0")/api" || exit 1
fail() { echo; echo "  $1"; echo "  Copy what is in this window and send it to Claude."; read -r -p "  Press Return to close. "; exit 1; }
PORT=8765
echo; echo "  Starting NGIS… (the first time can take a couple of minutes)"

if [ ! -x .venv/bin/python ]; then
  if command -v uv >/dev/null; then uv venv -q --python 3.12 .venv
  elif command -v python3.12 >/dev/null; then python3.12 -m venv .venv
  else fail "Python 3.12 is not installed."; fi
fi
if ! .venv/bin/python -c 'import fastapi, sqlalchemy, pypdf, argon2, jwt, PIL, multipart' 2>/dev/null; then
  if command -v uv >/dev/null; then uv pip install -q --python .venv -r requirements.txt
  else .venv/bin/python -m pip install -q -r requirements.txt; fi || fail "Could not install what the app needs. Are you online?"
fi
if command -v npm >/dev/null; then
  (cd ../web && { [ -d node_modules ] || npm ci --silent; } && npm run -s build >/dev/null) || fail "The website could not be built."
elif [ ! -d ../web/dist ]; then fail "Node.js is not installed."; fi

.venv/bin/python try_demo.py || fail "The sample letters could not be prepared."

# Optional: put a Gemini key in api/data/gemini-key.txt and AI switches on.
[ -f data/gemini-key.txt ] && export GEMINI_API_KEY="$(tr -d '[:space:]' < data/gemini-key.txt)"
export NGIS_DATABASE_URL="sqlite:///$PWD/data/try/ngis.db" NGIS_MEDIA_DIR="$PWD/data/try/media" NGIS_MEDIA_STORE=local

echo
echo "  ┌──────────────────────────────────────────┐"
echo "  │  NGIS is at  http://localhost:$PORT       │"
echo "  │                                          │"
echo "  │  Username:  sdo.hilsa                    │"
echo "  │  Password:  nalanda123                   │"
echo "  │                                          │"
echo "  │  Original demo (whole) :  localhost:8502 │"
echo "  │  Keep this window open while you try it. │"
echo "  └──────────────────────────────────────────┘"
echo
[ -z "$NGIS_NO_BROWSER" ] && (for _ in $(seq 30); do curl -sf "localhost:$PORT/api/health" >/dev/null && { open "http://localhost:$PORT"; break; }; sleep 1; done) &
# The original Streamlit demo, kept whole, runs beside the website (menu → "Original demo").
if [ -x ../.demo-venv/bin/streamlit ] || { command -v python3.12 >/dev/null && python3.12 -m venv ../.demo-venv && ../.demo-venv/bin/pip install -q -r ../requirements.txt; }; then
  (cd .. && .demo-venv/bin/streamlit run app.py --server.port 8502 --server.headless true --browser.gatherUsageStats false >/dev/null 2>&1) &
fi
trap 'kill 0' EXIT
.venv/bin/uvicorn ngis.main:app --host 127.0.0.1 --port $PORT --log-level warning
