#!/usr/bin/env bash
# Smart Irrigation - run every automated test suite that the machine can run.
#   deployment/scripts/run-tests.sh
# Optional: TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/smartirrigation_test
# to run the backend suite on PostgreSQL instead of SQLite.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PY="$ROOT/.venv/bin/python"; [ -x "$PY" ] || PY="${PYTHON:-python3}"
failed=0

echo "== Backend tests =="
(cd "$ROOT/backend" && "$PY" -m pytest) || failed=1

echo "== AI engine tests =="
(cd "$ROOT" && "$PY" -m pytest -q ai_engine/tests) || failed=1

if command -v g++ >/dev/null; then
    echo "== Firmware host tests (g++) =="
    "$ROOT/tests/firmware_host/run.sh" || failed=1
    "$ROOT/tests/firmware_host/syntax_check.sh" || failed=1
else
    echo "== Firmware host tests skipped: g++ not found =="
fi

if command -v mosquitto >/dev/null && command -v openssl >/dev/null; then
    echo "== Integration tests (real Mosquitto broker, TLS) =="
    (cd "$ROOT" && "$PY" -m pytest -q tests/integration) || failed=1
else
    echo "== MQTT integration tests skipped: mosquitto / openssl not found =="
fi

if [ "$failed" -ne 0 ]; then echo "Some tests failed."; exit 1; fi
echo "All executed test suites passed."
