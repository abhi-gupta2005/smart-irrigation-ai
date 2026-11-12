"""Authentication: registration, login, sessions, verification, password recovery, settings."""
from app.services import email_service

from .conftest import PASSWORD, register

API = "/api/v1/auth"


def test_register_login_and_profile(client):
    response = client.post(f"{API}/register", json={"email": "Asha@Example.com", "password": PASSWORD,
                                                    "full_name": "Asha"})
    assert response.status_code == 201
    body = response.json()
    assert body["user"]["email"] == "asha@example.com"  # normalised
    assert body["user"]["is_verified"] is False
    assert body["tokens"]["access_token"] and body["tokens"]["refresh_token"]
    assert "password" not in str(body).lower().replace("password_hash", "")

    login = client.post(f"{API}/login", json={"email": "asha@example.com", "password": PASSWORD})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = client.get(f"{API}/me", headers=headers)
    assert me.status_code == 200 and me.json()["full_name"] == "Asha"

    updated = client.patch(f"{API}/me", headers=headers, json={"full_name": "Asha K", "phone": "+91 99999"})
    assert updated.json()["full_name"] == "Asha K" and updated.json()["phone"] == "+91 99999"


def test_duplicate_email_weak_password_and_bad_credentials(client):
    register(client, "dup@example.com")
    again = client.post(f"{API}/register", json={"email": "dup@example.com", "password": PASSWORD})
    assert again.status_code == 409 and again.json()["code"] == "email_taken"

    weak = client.post(f"{API}/register", json={"email": "weak@example.com", "password": "abcdefgh"})
    assert weak.status_code == 400 and weak.json()["code"] == "weak_password"
    short = client.post(f"{API}/register", json={"email": "weak@example.com", "password": "a1"})
    assert short.status_code == 422

    wrong = client.post(f"{API}/login", json={"email": "dup@example.com", "password": "Wrong-pass-1"})
    unknown = client.post(f"{API}/login", json={"email": "nobody@example.com", "password": "Wrong-pass-1"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["detail"] == unknown.json()["detail"]  # no account enumeration


def test_protected_routes_require_a_valid_token(client):
    assert client.get(f"{API}/me").status_code == 401
    assert client.get("/api/v1/farms", headers={"Authorization": "Bearer not-a-token"}).status_code == 401
    assert client.get("/api/v1/analytics/dashboard").status_code == 401


def test_refresh_token_rotation_and_logout(client):
    client.post(f"{API}/register", json={"email": "r@example.com", "password": PASSWORD})
    tokens = client.post(f"{API}/login", json={"email": "r@example.com", "password": PASSWORD}).json()

    refreshed = client.post(f"{API}/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]
    # a refresh token is single-use
    assert client.post(f"{API}/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401

    headers = {"Authorization": f"Bearer {new_tokens['access_token']}"}
    assert client.post(f"{API}/logout", headers=headers,
                       json={"refresh_token": new_tokens["refresh_token"]}).status_code == 204
    assert client.post(f"{API}/refresh", json={"refresh_token": new_tokens["refresh_token"]}).status_code == 401


def test_email_verification_flow(client):
    body = client.post(f"{API}/register", json={"email": "v@example.com", "password": PASSWORD}).json()
    token = body["dev_verification_token"]  # development only: no SMTP server configured
    assert token and body["email_sent"] is False
    assert email_service.outbox and "/verify-email?token=" in email_service.outbox[-1].body

    assert client.post(f"{API}/verify-email", json={"token": "x" * 32}).status_code == 400
    assert client.post(f"{API}/verify-email", json={"token": token}).status_code == 200
    assert client.post(f"{API}/verify-email", json={"token": token}).status_code == 400  # single use
    headers = {"Authorization": f"Bearer {body['tokens']['access_token']}"}
    assert client.get(f"{API}/me", headers=headers).json()["is_verified"] is True


def test_password_reset_flow_revokes_sessions(client):
    client.post(f"{API}/register", json={"email": "p@example.com", "password": PASSWORD})
    old = client.post(f"{API}/login", json={"email": "p@example.com", "password": PASSWORD}).json()

    unknown = client.post(f"{API}/forgot-password", json={"email": "nobody@example.com"})
    assert unknown.status_code == 200 and unknown.json()["dev_token"] is None  # same answer, no leak

    token = client.post(f"{API}/forgot-password", json={"email": "p@example.com"}).json()["dev_token"]
    assert token
    assert client.post(f"{API}/reset-password", json={"token": token, "new_password": "short1"}).status_code == 422
    new_password = "An0ther-Passw0rd"
    assert client.post(f"{API}/reset-password", json={"token": token, "new_password": new_password}).status_code == 200
    assert client.post(f"{API}/reset-password", json={"token": token, "new_password": new_password}).status_code == 400

    assert client.post(f"{API}/login", json={"email": "p@example.com", "password": PASSWORD}).status_code == 401
    assert client.post(f"{API}/login", json={"email": "p@example.com", "password": new_password}).status_code == 200
    assert client.post(f"{API}/refresh", json={"refresh_token": old["refresh_token"]}).status_code == 401


def test_change_password(client, auth):
    bad = client.post(f"{API}/change-password", headers=auth,
                      json={"current_password": "nope-nope-1", "new_password": "N3w-Passw0rd-x"})
    assert bad.status_code == 401
    ok = client.post(f"{API}/change-password", headers=auth,
                     json={"current_password": PASSWORD, "new_password": "N3w-Passw0rd-x"})
    assert ok.status_code == 204
    assert client.post(f"{API}/login", json={"email": "farmer@example.com",
                                             "password": "N3w-Passw0rd-x"}).status_code == 200


def test_user_settings(client, auth):
    settings = client.get(f"{API}/settings", headers=auth).json()
    assert settings["timezone"] == "Asia/Kolkata" and settings["email_notifications"] is False
    assert settings["email_delivery_configured"] is False
    assert settings["notification_prefs"]["tank_empty"] == {"label": "Tank empty / low", "in_app": True,
                                                            "email": True}

    updated = client.put(f"{API}/settings", headers=auth, json={
        "timezone": "Asia/Kolkata", "high_temperature_c": 38, "dashboard_refresh_s": 10,
        "notification_prefs": {"irrigation_started": {"in_app": False, "email": False}}})
    assert updated.status_code == 200
    assert updated.json()["notification_prefs"]["irrigation_started"]["in_app"] is False
    assert updated.json()["high_temperature_c"] == 38

    assert client.put(f"{API}/settings", headers=auth, json={"timezone": "Mars/Olympus"}).status_code == 400
    assert client.put(f"{API}/settings", headers=auth,
                      json={"notification_prefs": {"made_up": {"in_app": True, "email": False}}}).status_code == 400
