"""Test configuration.

By default the suite runs on a temporary SQLite database. To run it against PostgreSQL:

    TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/smartirrigation_test pytest
"""
from __future__ import annotations

import os
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="smartirrigation-tests-"))
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["JWT_SECRET"] = "test-secret-not-used-anywhere-else-0123456789abcdef"
os.environ["AUTH_PROVIDER"] = "local"
os.environ["REQUIRE_EMAIL_VERIFICATION"] = "false"
os.environ["STORAGE_PROVIDER"] = "local"
os.environ["LOCAL_STORAGE_DIR"] = str(_TMP / "storage")
os.environ["MQTT_ENABLED"] = "false"
os.environ["MQTT_PASSWD_FILE"] = ""
os.environ["SIMULATOR_ENABLED"] = "true"
os.environ["SIMULATOR_INTERVAL_S"] = "3600"  # tests tick simulated devices explicitly
os.environ["SIMULATOR_TIME_SCALE"] = "60"
os.environ["WORKERS_ENABLED"] = "false"
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["AUTH_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["SMTP_HOST"] = ""
os.environ["WEATHER_BASE_URL"] = "https://weather.test/v1/forecast"

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import session as db_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.mqtt import handlers  # noqa: E402
from app.mqtt.bus import reset_bus  # noqa: E402
from app.security.rate_limit import limiter  # noqa: E402
from app.services import email_service, weather_service  # noqa: E402
from app.services.auth import set_auth_provider  # noqa: E402
from app.services.storage import set_storage  # noqa: E402
from app.simulator.manager import get_simulator, reset_simulator  # noqa: E402

PASSWORD = "Str0ng-Passw0rd!"


def _no_network(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("network disabled in tests", request=request)


@pytest.fixture(autouse=True)
def clean_state():
    """Fresh schema and fresh singletons for every test."""
    reset_simulator()
    reset_bus()
    Base.metadata.drop_all(db_session.engine)
    Base.metadata.create_all(db_session.engine)
    limiter.reset()
    email_service.outbox.clear()
    set_auth_provider(None)
    set_storage(None)
    weather_service.set_transport(httpx.MockTransport(_no_network))
    for key in handlers.stats:
        handlers.stats[key] = 0
    yield
    reset_simulator()
    reset_bus()


@pytest.fixture
def client(clean_state):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db(client):
    session = db_session.SessionLocal()
    try:
        yield session
    finally:
        session.close()


def register(client: TestClient, email: str = "farmer@example.com", name: str = "Test Farmer") -> dict:
    response = client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD,
                                                          "full_name": name})
    assert response.status_code == 201, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['tokens']['access_token']}"}


@pytest.fixture
def auth(client) -> dict:
    return register(client)


@pytest.fixture
def other_auth(client) -> dict:
    return register(client, "someone.else@example.com", "Other User")


def make_farm(client: TestClient, headers: dict, with_location: bool = True, **overrides) -> dict:
    payload = {"name": "Green Acres", "location_name": "Lucknow", "area_ha": 2.5, "timezone": "Asia/Kolkata"}
    if with_location:
        payload.update(latitude=26.85, longitude=80.95)
    payload.update(overrides)
    response = client.post("/api/v1/farms", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def make_field(client: TestClient, headers: dict, farm_id: str, **overrides) -> dict:
    payload = {"farm_id": farm_id, "name": "North field", "area_m2": 400, "soil_type": "loam"}
    payload.update(overrides)
    response = client.post("/api/v1/fields", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def make_crop_record(client: TestClient, headers: dict, field_id: str, crop: str = "wheat",
                     days_ago: int = 45) -> dict:
    crops = client.get("/api/v1/crops", headers=headers).json()
    crop_id = next(c["id"] for c in crops if c["name"] == crop)
    response = client.post("/api/v1/crops/records", headers=headers, json={
        "field_id": field_id, "crop_id": crop_id,
        "planting_date": (date.today() - timedelta(days=days_ago)).isoformat()})
    assert response.status_code == 201, response.text
    return response.json()


def make_zone(client: TestClient, headers: dict, field_id: str, **overrides) -> dict:
    payload = {"field_id": field_id, "name": "Zone A", "area_m2": 50, "flow_rate_lpm": 8.0,
               "max_duration_s": 600, "max_litres_per_event": 60, "max_daily_litres": 200,
               "min_interval_minutes": 0}
    payload.update(overrides)
    response = client.post("/api/v1/zones", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def make_device(client: TestClient, headers: dict, zone_id=None, simulated: bool = True,
                name: str = "Controller 1") -> dict:
    response = client.post("/api/v1/devices", headers=headers,
                           json={"name": name, "zone_id": zone_id, "simulated": simulated})
    assert response.status_code == 201, response.text
    return response.json()


class Rig:
    """A complete simulated installation: farm -> field (+crop) -> zone -> simulated controller."""

    def __init__(self, client: TestClient, headers: dict, crop: str = "wheat", **zone_overrides):
        self.client, self.headers = client, headers
        self.farm = make_farm(client, headers)
        self.field = make_field(client, headers, self.farm["id"])
        self.crop_record = make_crop_record(client, headers, self.field["id"], crop)
        self.zone = make_zone(client, headers, self.field["id"], **zone_overrides)
        self.credentials = make_device(client, headers, self.zone["id"])
        self.device = self.credentials["device"]
        self.sim = get_simulator().get(self.device["device_uid"])
        assert self.sim is not None
        # The simulated device runs on its own clock, started 5 minutes in the past, so tests can
        # fast-forward through irrigation runs without producing readings "from the future".
        self.now = time.time() - 300
        self.sim.inject(soil_moisture=45.0, tank_level=80.0, rain=False)
        self.tick()

    def tick(self, seconds: float = 0.0, steps: int = 1) -> dict:
        """Advance the simulated device clock and publish telemetry."""
        payload = {}
        for _ in range(steps):
            self.now += seconds / steps if seconds else 0.0
            payload = self.sim.tick(self.now)
        return payload

    def state(self) -> dict:
        response = self.client.get(f"/api/v1/irrigation/zones/{self.zone['id']}/state", headers=self.headers)
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def rig(client, auth) -> Rig:
    return Rig(client, auth)
