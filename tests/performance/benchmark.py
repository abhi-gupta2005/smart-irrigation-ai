"""Small performance benchmark (single process, not a load test).

    python tests/performance/benchmark.py                       # temporary SQLite database
    TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/smartirrigation_test \
        python tests/performance/benchmark.py                   # PostgreSQL (tables are recreated!)

Measured in-process through the real application (FastAPI TestClient, no network hop):
  * telemetry ingestion  - messages per second through topic parsing, payload validation,
                           device lookup and the database insert (one transaction per message,
                           exactly as the MQTT handler does it)
  * request latency      - median and 95th percentile of the endpoints the web app polls

The numbers depend on the machine; they are meant for comparing changes, not as a capacity claim.
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="smartirrigation-bench-"))
os.environ.update({
    "ENVIRONMENT": "test",
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(TMP / 'bench.db').as_posix()}",
    "JWT_SECRET": "benchmark-secret-0123456789abcdef0123456789abcdef",
    "AUTH_PROVIDER": "local", "STORAGE_PROVIDER": "local", "LOCAL_STORAGE_DIR": str(TMP / "storage"),
    "MQTT_ENABLED": "false", "MQTT_PASSWD_FILE": "", "SIMULATOR_ENABLED": "false", "WORKERS_ENABLED": "false",
    "SMTP_HOST": "", "RATE_LIMIT_PER_MINUTE": "10000000", "AUTH_RATE_LIMIT_PER_MINUTE": "10000000",
    "WEATHER_BASE_URL": "https://weather.invalid/v1/forecast", "WEATHER_TIMEOUT_S": "1", "LOG_LEVEL": "WARNING",
})
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.db import session as db_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.mqtt import handlers  # noqa: E402

API = "/api/v1"
MESSAGES = int(os.environ.get("BENCH_MESSAGES", "3000"))
REQUESTS = int(os.environ.get("BENCH_REQUESTS", "100"))


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def main() -> None:
    Base.metadata.drop_all(db_session.engine)
    Base.metadata.create_all(db_session.engine)
    with TestClient(app) as client:
        tokens = client.post(f"{API}/auth/register", json={"email": "bench@example.com",
                                                           "password": "Str0ng-Passw0rd!"}).json()["tokens"]
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        farm = client.post(f"{API}/farms", headers=headers, json={"name": "Bench farm"}).json()
        field = client.post(f"{API}/fields", headers=headers, json={
            "farm_id": farm["id"], "name": "Field", "area_m2": 400, "soil_type": "loam"}).json()
        crops = client.get(f"{API}/crops", headers=headers).json()
        client.post(f"{API}/crops/records", headers=headers, json={
            "field_id": field["id"], "crop_id": next(c["id"] for c in crops if c["name"] == "wheat"),
            "planting_date": (date.today() - timedelta(days=50)).isoformat()})
        zone = client.post(f"{API}/zones", headers=headers, json={
            "field_id": field["id"], "name": "Zone", "area_m2": 40, "flow_rate_lpm": 8.0}).json()
        device = client.post(f"{API}/devices", headers=headers, json={
            "name": "Bench controller", "zone_id": zone["id"], "simulated": False}).json()["device"]
        uid = device["device_uid"]

        # ---- telemetry ingestion ---------------------------------------------------------
        now = int(time.time())
        topic = f"smartirrigation/{uid}/telemetry"
        payloads = [json.dumps({
            "v": 1, "device_id": uid, "farm_id": farm["id"], "zone_id": zone["id"],
            "ts": now - (MESSAGES - i) * 28, "seq": i, "soil_moisture": 35 + (i % 200) / 10,
            "temperature": 24 + (i % 50) / 10, "humidity": 60.0, "light": 20000.0, "rain": False,
            "rain_level": 2.0, "flow_lpm": 0.0, "total_litres": 120.5, "tank_level": 80.0,
            "pump": False, "valve": False}) for i in range(MESSAGES)]
        started = time.perf_counter()
        accepted = sum(1 for p in payloads if handlers.dispatch_message(topic, p))
        elapsed = time.perf_counter() - started
        print(f"database: {db_session.engine.dialect.name}")
        print(f"telemetry ingestion: {accepted}/{MESSAGES} messages in {elapsed:.2f} s "
              f"= {accepted / elapsed:.0f} messages/s ({1000 * elapsed / MESSAGES:.2f} ms each)")

        # ---- request latency ---------------------------------------------------------------
        endpoints = [
            ("GET", f"{API}/analytics/dashboard", None),
            ("GET", f"{API}/sensors/latest", None),
            ("GET", f"{API}/sensors/history?zone_id={zone['id']}", None),
            ("GET", f"{API}/irrigation/zones/{zone['id']}/state", None),
            ("GET", f"{API}/analytics/summary?zone_id={zone['id']}", None),
            ("GET", f"{API}/notifications/unread-count", None),
            ("POST", f"{API}/predictions/zones/{zone['id']}", {}),
        ]
        print(f"request latency over {REQUESTS} calls each ({MESSAGES} stored readings):")
        for method, url, body in endpoints:
            timings = []
            for _ in range(REQUESTS):
                t0 = time.perf_counter()
                response = client.request(method, url, headers=headers, json=body)
                timings.append(1000 * (time.perf_counter() - t0))
                assert response.status_code < 300, (url, response.status_code, response.text[:200])
            print(f"  {method:4} {url.split('?')[0].replace(zone['id'], '{zone}'):48} "
                  f"median {statistics.median(timings):6.1f} ms   p95 {percentile(timings, 0.95):6.1f} ms")


if __name__ == "__main__":
    main()
