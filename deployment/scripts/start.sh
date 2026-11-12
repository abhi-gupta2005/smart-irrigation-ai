#!/usr/bin/env bash
# Smart Irrigation - start the backend and the web application (Linux / macOS / WSL).
#   deployment/scripts/start.sh          built web app
#   deployment/scripts/start.sh --dev    hot reload while editing code
# Stop both with Ctrl+C.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || { echo "Run deployment/scripts/setup.sh first." >&2; exit 1; }
[ -f "$ROOT/backend/.env" ] || { echo "backend/.env is missing - run deployment/scripts/setup.sh first." >&2; exit 1; }

RELOAD=""; NPM_SCRIPT="start"
if [ "${1:-}" = "--dev" ]; then RELOAD="--reload"; NPM_SCRIPT="dev"; fi

trap 'kill 0' EXIT INT TERM
(cd "$ROOT/backend" && exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 $RELOAD) &
(cd "$ROOT/frontend" && exec npm run "$NPM_SCRIPT") &
echo "Backend:  http://localhost:8000   (API documentation: http://localhost:8000/docs)"
echo "Web app:  http://localhost:3000"
wait
