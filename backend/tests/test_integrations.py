"""Optional integrations tested against mocked HTTP transports (no live service is contacted),
plus MQTT topic / payload contract tests and the rate limiter."""
import time

import httpx
import jwt
import pytest
from sqlalchemy import select

from app.config.settings import get_settings
from app.models import User
from app.mqtt import topics
from app.mqtt.payloads import AckPayload, CommandPayload, StatusPayload, TelemetryPayload
from app.security.rate_limit import SlidingWindowLimiter
from app.services.errors import AuthError, ConflictError, NotFoundError
from app.services.storage import LocalStorage, SupabaseStorage

SB_USER = {"id": "11111111-2222-3333-4444-555555555555", "email": "sb@example.com",
           "email_confirmed_at": "2026-01-01T00:00:00Z", "user_metadata": {"full_name": "Supa User"}}


@pytest.fixture
def supabase_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "supabase_url", "https://project.supabase.co")
    monkeypatch.setattr(settings, "supabase_anon_key", "anon-key")
    monkeypatch.setattr(settings, "supabase_service_role_key", "service-key")
    monkeypatch.setattr(settings, "supabase_jwt_secret", "supabase-jwt-secret-0123456789abcdef")
    return settings


def test_supabase_auth_provider_with_mocked_gotrue(client, db, supabase_settings):
    from app.services.auth.supabase import SupabaseAuthProvider

    seen = []

    def gotrue(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, dict(request.url.params)))
        assert request.headers["apikey"] == "anon-key"
        if request.url.path.endswith("/token"):
            body = __import__("json").loads(request.content)
            if body.get("password") == "wrong":
                return httpx.Response(400, json={"error_code": "invalid_credentials",
                                                 "msg": "Invalid login credentials"})
            return httpx.Response(200, json={"access_token": "sb-access", "refresh_token": "sb-refresh",
                                             "expires_in": 3600, "user": SB_USER})
        if request.url.path.endswith("/signup"):
            return httpx.Response(200, json={**SB_USER, "identities": []})  # already registered
        if request.url.path.endswith("/recover"):
            return httpx.Response(200, json={})
        return httpx.Response(404, json={"msg": "not found"})

    provider = SupabaseAuthProvider(transport=httpx.MockTransport(gotrue))
    user, tokens = provider.login(db, "sb@example.com", "pw")
    assert tokens.access_token == "sb-access" and tokens.refresh_token == "sb-refresh"
    assert user.external_id == SB_USER["id"] and user.auth_provider == "supabase" and user.is_verified
    assert db.scalar(select(User).where(User.email == "sb@example.com")).full_name == "Supa User"
    assert seen[0] == ("POST", "/auth/v1/token", {"grant_type": "password"})

    with pytest.raises(AuthError):
        provider.login(db, "sb@example.com", "wrong")
    with pytest.raises(ConflictError):
        provider.register(db, "sb@example.com", "pw-123456", "x")
    assert provider.request_password_reset(db, "sb@example.com").emailed is True
    assert seen[-1][2]["redirect_to"].endswith("/reset-password")

    # access tokens are verified locally with the project's JWT secret
    good = jwt.encode({"sub": SB_USER["id"], "email": "sb@example.com", "aud": "authenticated",
                       "exp": int(time.time()) + 600}, supabase_settings.supabase_jwt_secret, algorithm="HS256")
    assert provider.authenticate(db, good).id == user.id
    forged = jwt.encode({"sub": SB_USER["id"], "email": "sb@example.com", "aud": "authenticated",
                         "exp": int(time.time()) + 600}, "another-secret-another-secret-0000", algorithm="HS256")
    with pytest.raises(AuthError):
        provider.authenticate(db, forged)
    expired = jwt.encode({"sub": SB_USER["id"], "aud": "authenticated", "exp": int(time.time()) - 10},
                         supabase_settings.supabase_jwt_secret, algorithm="HS256")
    with pytest.raises(AuthError):
        provider.authenticate(db, expired)


def test_supabase_storage_with_mocked_api(supabase_settings):
    objects = {}

    def storage_api(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer service-key"
        key = request.url.path.split("/object/crop-images/")[1]
        if request.method == "POST":
            objects[key] = request.content
            return httpx.Response(200, json={"Key": key})
        if request.method == "GET":
            return httpx.Response(200, content=objects[key]) if key in objects else httpx.Response(404)
        objects.pop(key, None)
        return httpx.Response(200, json={})

    storage = SupabaseStorage(transport=httpx.MockTransport(storage_api))
    storage.save("u/f/z/img.jpg", b"jpeg-bytes", "image/jpeg")
    assert storage.load("u/f/z/img.jpg") == b"jpeg-bytes"
    storage.delete("u/f/z/img.jpg")
    with pytest.raises(NotFoundError):
        storage.load("u/f/z/img.jpg")


def test_local_storage_rejects_path_traversal(tmp_path):
    storage = LocalStorage(tmp_path / "store")
    storage.save("a/b/c.jpg", b"x", "image/jpeg")
    assert storage.load("a/b/c.jpg") == b"x"
    for bad in ("../outside.jpg", "/etc/passwd", "a/../../x", "a b.jpg"):
        with pytest.raises(ValueError):
            storage.save(bad, b"x", "image/jpeg")
    storage.delete("a/b/c.jpg")
    with pytest.raises(NotFoundError):
        storage.load("a/b/c.jpg")


# ---------------------------------------------------------------------- MQTT contract
def test_topic_layout():
    assert topics.topic_for("esp32-ab12", "telemetry") == "smartirrigation/esp32-ab12/telemetry"
    assert topics.subscriptions() == ["smartirrigation/+/telemetry", "smartirrigation/+/status",
                                      "smartirrigation/+/ack", "smartirrigation/+/alerts"]
    assert topics.parse_topic("smartirrigation/esp32-ab12/ack") == ("esp32-ab12", "ack")
    for bad in ("smartirrigation/esp32-ab12", "other/esp32-ab12/ack", "smartirrigation/a b/ack",
                "smartirrigation/esp32-ab12/unknown", "smartirrigation/esp32-ab12/ack/extra",
                "smartirrigation/+/ack", "smartirrigation/#"):
        assert topics.parse_topic(bad) is None


def test_payload_validation():
    t = TelemetryPayload.model_validate({"device_id": "esp32-1", "soil_moisture": "41.5", "temperature": 999,
                                         "humidity": None, "tank_level": True, "unknown_field": 1})
    assert t.soil_moisture == 41.5 and t.temperature is None and t.tank_level is None
    assert sorted(t.invalid_fields) == ["tank_level", "temperature"]
    with pytest.raises(Exception):
        TelemetryPayload.model_validate({"device_id": "bad id with spaces"})
    with pytest.raises(Exception):
        StatusPayload.model_validate({"device_id": "esp32-1", "state": "sleeping"})
    with pytest.raises(Exception):
        AckPayload.model_validate({"device_id": "esp32-1", "command_id": "123", "status": "accepted"})

    wire = CommandPayload(command_id="6f1c1f0e-7f39-4f0b-9c0a-0d4c3b2a1f00", type="pump_on", duration_s=120,
                          max_litres=16.0, issued_at=1794400000, expires_at=1794400120).to_wire()
    assert wire == {"command_id": "6f1c1f0e-7f39-4f0b-9c0a-0d4c3b2a1f00", "type": "pump_on", "valve": 0,
                    "duration_s": 120, "max_litres": 16.0, "issued_at": 1794400000, "expires_at": 1794400120}


def test_rate_limiter():
    limiter = SlidingWindowLimiter(window_s=60)
    assert all(limiter.allow("ip", 3)[0] for _ in range(3))
    allowed, retry_after = limiter.allow("ip", 3)
    assert allowed is False and 1 <= retry_after <= 60
    assert limiter.allow("other-ip", 3)[0] is True


def test_rate_limit_middleware_returns_429(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_rate_limit_per_minute", 3)
    codes = [client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "x1x1x1x1"}).status_code
             for _ in range(5)]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]


def test_openapi_document_and_health(client):
    spec = client.get("/openapi.json").json()
    assert spec["info"]["title"] == "Smart Irrigation API"
    for prefix in ("auth", "farms", "fields", "zones", "devices", "sensors", "crops", "ai", "predictions",
                   "irrigation", "analytics", "notifications"):
        assert any(p.startswith(f"/api/v1/{prefix}") for p in spec["paths"]), prefix
    assert client.get("/health").json()["status"] == "ok"
    status = client.get("/api/v1/system/status").json()
    assert status["simulator_enabled"] is True and status["mqtt"]["enabled"] is False
    assert status["models"]["crop_identification"]["available"] is False
