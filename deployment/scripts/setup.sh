#!/usr/bin/env bash
# Smart Irrigation - one-time setup on Linux / macOS / WSL.     Usage: deployment/scripts/setup.sh
# Creates .venv, installs backend + AI dependencies, writes a quick-start backend/.env
# (SQLite + built-in device simulator) and installs and builds the web application.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PYTHON="${PYTHON:-python3}"

command -v "$PYTHON" >/dev/null || { echo "Python 3.11+ is required (https://www.python.org/downloads/)." >&2; exit 1; }
command -v node >/dev/null || { echo "Node.js 20 LTS is required (https://nodejs.org/)." >&2; exit 1; }
"$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
    || { echo "Python 3.11 or newer is required." >&2; exit 1; }

echo "[1/4] Creating the Python environment in .venv ..."
[ -d "$ROOT/.venv" ] || "$PYTHON" -m venv "$ROOT/.venv"
PY="$ROOT/.venv/bin/python"

echo "[2/4] Installing backend and AI packages ..."
"$PY" -m pip install --upgrade pip
"$PY" -m pip install -r "$ROOT/backend/requirements.txt"

echo "[3/4] Writing backend/.env ..."
if [ -f "$ROOT/backend/.env" ]; then
    echo "      backend/.env already exists - left unchanged."
else
    SECRET="$("$PY" -c 'import secrets; print(secrets.token_urlsafe(48))')"
    cat > "$ROOT/backend/.env" <<ENV
# Created by deployment/scripts/setup.sh - quick start: SQLite database + built-in device simulator.
# Every available setting is explained in backend/.env.example.
ENVIRONMENT=development
DATABASE_URL=sqlite:///./smart_irrigation_dev.db
AUTO_CREATE_TABLES=true
JWT_SECRET=$SECRET
SIMULATOR_ENABLED=true
MQTT_ENABLED=false
ENV
    chmod 600 "$ROOT/backend/.env"
fi

echo "[4/4] Installing and building the web application ..."
cd "$ROOT/frontend"
[ -f .env.local ] || cp .env.example .env.local
npm install
npm run build

echo
echo "Setup finished. Start the application with: deployment/scripts/start.sh"
