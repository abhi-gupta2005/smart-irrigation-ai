"""Supabase Auth (GoTrue) provider.

INTEGRATION STATUS: implemented against the documented Supabase Auth REST API and
unit-tested with a mocked HTTP transport (backend/tests/test_integrations.py).
It has NOT been exercised against a live Supabase project in this repository's
test run. To activate it set in backend/.env:

    AUTH_PROVIDER=supabase
    SUPABASE_URL=https://<project-ref>.supabase.co
    SUPABASE_ANON_KEY=<anon / publishable key>
    SUPABASE_JWT_SECRET=<JWT secret>      # optional: enables local token verification

Supabase sends the verification and password-recovery e-mails itself. Configure the
"Site URL" / redirect URL of the Supabase project to FRONTEND_URL so that the
recovery link lands on /reset-password (the access token of the recovery session is
then passed to ``reset_password``).
"""
from __future__ import annotations

import logging
import time
from typing import Optional

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.models import User, UserSettings, utcnow
from app.services.errors import AuthError, ConflictError, ServiceError, UnavailableError

from .base import RegistrationResult, TokenDispatch, TokenPair

log = logging.getLogger(__name__)


class SupabaseAuthProvider:
    name = "supabase"

    def __init__(self, transport: Optional[httpx.BaseTransport] = None) -> None:
        settings = get_settings()
        if not settings.supabase_url or not settings.supabase_anon_key:
            raise RuntimeError("AUTH_PROVIDER=supabase requires SUPABASE_URL and SUPABASE_ANON_KEY")
        self._base = settings.supabase_url.rstrip("/") + "/auth/v1"
        self._anon_key = settings.supabase_anon_key
        self._jwt_secret = settings.supabase_jwt_secret
        self._client = httpx.Client(timeout=15.0, transport=transport)
        self._verified_cache: dict[str, tuple[float, dict]] = {}

    # ------------------------------------------------------------------ HTTP
    def _request(self, method: str, path: str, *, json: Optional[dict] = None,
                 bearer: Optional[str] = None, params: Optional[dict] = None) -> dict:
        headers = {"apikey": self._anon_key, "Content-Type": "application/json"}
        headers["Authorization"] = f"Bearer {bearer or self._anon_key}"
        try:
            resp = self._client.request(method, self._base + path, json=json, headers=headers, params=params)
        except httpx.HTTPError as exc:
            raise UnavailableError("Authentication service is unreachable", code="auth_unavailable") from exc
        if resp.status_code >= 400:
            try:
                body = resp.json()
            except ValueError:
                body = {}
            message = body.get("msg") or body.get("error_description") or body.get("message") or "Request failed"
            if resp.status_code in (400, 401, 403):
                raise AuthError(message, code=body.get("error_code") or "invalid_credentials")
            if resp.status_code == 422:
                raise ServiceError(message, code=body.get("error_code") or "invalid_request")
            if resp.status_code == 429:
                raise ServiceError("Too many attempts. Please wait and try again.", code="rate_limited")
            raise UnavailableError(message, code="auth_unavailable")
        return resp.json() if resp.content else {}

    # ------------------------------------------------------------------ helpers
    def _sync_user(self, db: Session, sb_user: dict) -> User:
        """Mirror the Supabase user locally so farms/devices can reference it."""
        external_id = str(sb_user.get("id") or sb_user.get("sub"))
        email = (sb_user.get("email") or "").lower()
        if not external_id or not email:
            raise AuthError("Invalid user payload from authentication service")
        user = db.scalar(select(User).where(User.external_id == external_id))
        if user is None:
            user = db.scalar(select(User).where(User.email == email))
        verified = bool(sb_user.get("email_confirmed_at") or sb_user.get("confirmed_at")
                        or (sb_user.get("user_metadata") or {}).get("email_verified"))
        full_name = (sb_user.get("user_metadata") or {}).get("full_name", "")
        if user is None:
            user = User(email=email, full_name=full_name, auth_provider="supabase",
                        external_id=external_id, is_verified=verified)
            user.settings = UserSettings()
            db.add(user)
        else:
            user.external_id = external_id
            user.auth_provider = "supabase"
            user.is_verified = verified or user.is_verified
            if full_name and not user.full_name:
                user.full_name = full_name
        db.flush()
        return user

    @staticmethod
    def _tokens(body: dict) -> TokenPair:
        return TokenPair(access_token=body["access_token"], refresh_token=body["refresh_token"],
                         expires_in=int(body.get("expires_in", 3600)))

    # ------------------------------------------------------------------ API
    def register(self, db: Session, email: str, password: str, full_name: str) -> RegistrationResult:
        body = self._request("POST", "/signup", json={"email": email, "password": password,
                                                      "data": {"full_name": full_name}})
        sb_user = body.get("user") or body
        if sb_user.get("identities") == []:
            raise ConflictError("An account with this e-mail already exists", code="email_taken")
        user = self._sync_user(db, sb_user)
        tokens = self._tokens(body) if body.get("access_token") else None
        db.commit()
        return RegistrationResult(user=user, tokens=tokens, verification_required=tokens is None)

    def login(self, db: Session, email: str, password: str, user_agent: str = "") -> tuple[User, TokenPair]:
        body = self._request("POST", "/token", params={"grant_type": "password"},
                             json={"email": email, "password": password})
        user = self._sync_user(db, body["user"])
        user.last_login_at = utcnow()
        db.commit()
        return user, self._tokens(body)

    def refresh(self, db: Session, refresh_token: str) -> tuple[User, TokenPair]:
        body = self._request("POST", "/token", params={"grant_type": "refresh_token"},
                             json={"refresh_token": refresh_token})
        user = self._sync_user(db, body["user"])
        db.commit()
        return user, self._tokens(body)

    def logout(self, db: Session, refresh_token: Optional[str], access_token: Optional[str]) -> None:
        if access_token:
            try:
                self._request("POST", "/logout", bearer=access_token)
            except ServiceError as exc:  # already expired etc.
                log.info("Supabase logout ignored: %s", exc.detail)

    def authenticate(self, db: Session, access_token: str) -> User:
        claims: Optional[dict] = None
        if self._jwt_secret:
            try:
                claims = jwt.decode(access_token, self._jwt_secret, algorithms=["HS256"],
                                    audience="authenticated")
                claims = {"id": claims["sub"], "email": claims.get("email"),
                          "user_metadata": claims.get("user_metadata") or {},
                          "email_confirmed_at": True}
            except jwt.PyJWTError as exc:
                raise AuthError("Invalid access token", code="invalid_token") from exc
        else:
            cached = self._verified_cache.get(access_token)
            if cached and cached[0] > time.monotonic():
                claims = cached[1]
            else:
                claims = self._request("GET", "/user", bearer=access_token)
                self._verified_cache[access_token] = (time.monotonic() + 60.0, claims)
                if len(self._verified_cache) > 2000:
                    self._verified_cache.clear()
        user = self._sync_user(db, claims)
        if not user.is_active:
            raise AuthError("Invalid access token", code="invalid_token")
        db.commit()
        return user

    def verify_email(self, db: Session, token: str) -> None:
        self._request("POST", "/verify", json={"type": "signup", "token_hash": token})

    def resend_verification(self, db: Session, email: str) -> TokenDispatch:
        self._request("POST", "/resend", json={"type": "signup", "email": email})
        return TokenDispatch(emailed=True)

    def request_password_reset(self, db: Session, email: str) -> TokenDispatch:
        settings = get_settings()
        self._request("POST", "/recover", json={"email": email},
                      params={"redirect_to": settings.frontend_url.rstrip("/") + "/reset-password"})
        return TokenDispatch(emailed=True)

    def reset_password(self, db: Session, token: str, new_password: str) -> None:
        # ``token`` is the access token of the recovery session issued by Supabase.
        self._request("PUT", "/user", json={"password": new_password}, bearer=token)

    def change_password(self, db: Session, user: User, current_password: str, new_password: str,
                        access_token: str = "") -> None:
        # Re-authenticate with the current password, then update it.
        body = self._request("POST", "/token", params={"grant_type": "password"},
                             json={"email": user.email, "password": current_password})
        self._request("PUT", "/user", json={"password": new_password}, bearer=body["access_token"])
