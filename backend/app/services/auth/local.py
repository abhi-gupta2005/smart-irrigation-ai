"""Self-contained e-mail / password authentication with rotating refresh tokens."""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.models import AuthToken, User, UserSession, UserSettings, utcnow
from app.security.passwords import hash_password, validate_password_strength, verify_password
from app.security.tokens import (
    TokenError, create_access_token, decode_access_token, generate_opaque_token, hash_token,
)
from app.services import email_service
from app.services.errors import AuthError, ConflictError, ForbiddenError, ServiceError

from .base import RegistrationResult, TokenDispatch, TokenPair

log = logging.getLogger(__name__)

VERIFY_TTL = timedelta(hours=48)
RESET_TTL = timedelta(hours=1)


class LocalAuthProvider:
    name = "local"

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _normalise_email(email: str) -> str:
        return email.strip().lower()

    def _issue_tokens(self, db: Session, user: User, user_agent: str = "") -> TokenPair:
        settings = get_settings()
        access, expires_in = create_access_token(user.id, user.email)
        refresh = generate_opaque_token(48)
        db.add(
            UserSession(
                user_id=user.id,
                token_hash=hash_token(refresh),
                user_agent=(user_agent or "")[:300],
                expires_at=utcnow() + timedelta(days=settings.refresh_token_days),
            )
        )
        return TokenPair(access_token=access, refresh_token=refresh, expires_in=expires_in)

    def _create_one_time_token(self, db: Session, user: User, purpose: str, ttl: timedelta) -> str:
        # Invalidate earlier unused tokens of the same purpose.
        for old in db.scalars(
            select(AuthToken).where(
                AuthToken.user_id == user.id, AuthToken.purpose == purpose, AuthToken.used_at.is_(None)
            )
        ):
            old.used_at = utcnow()
        token = generate_opaque_token(32)
        db.add(AuthToken(user_id=user.id, purpose=purpose, token_hash=hash_token(token),
                         expires_at=utcnow() + ttl))
        return token

    def _consume_one_time_token(self, db: Session, token: str, purpose: str) -> User:
        row = db.scalar(
            select(AuthToken).where(AuthToken.token_hash == hash_token(token), AuthToken.purpose == purpose)
        )
        if row is None or row.used_at is not None or row.expires_at < utcnow():
            raise ServiceError("This link is invalid or has expired", code="invalid_token")
        user = db.get(User, row.user_id)
        if user is None or not user.is_active:
            raise ServiceError("This link is invalid or has expired", code="invalid_token")
        row.used_at = utcnow()
        return user

    def _dispatch(self, user: User, subject: str, path: str, token: str, intro: str) -> TokenDispatch:
        settings = get_settings()
        link = f"{settings.frontend_url.rstrip('/')}{path}?token={token}"
        emailed = email_service.send_email(
            user.email, subject, f"Hello {user.full_name or user.email},\n\n{intro}\n\n{link}\n\n"
            "If you did not request this, you can ignore this e-mail.\n\n— Smart Irrigation"
        )
        # Development convenience ONLY: expose the token when no mail server exists.
        dev_token = token if (not emailed and not settings.is_production) else None
        return TokenDispatch(emailed=emailed, dev_token=dev_token)

    # ------------------------------------------------------------------ API
    def register(self, db: Session, email: str, password: str, full_name: str) -> RegistrationResult:
        settings = get_settings()
        email = self._normalise_email(email)
        try:
            validate_password_strength(password)
        except ValueError as exc:
            raise ServiceError(str(exc), code="weak_password") from exc
        if db.scalar(select(User).where(User.email == email)) is not None:
            raise ConflictError("An account with this e-mail already exists", code="email_taken")
        user = User(
            email=email,
            full_name=full_name.strip(),
            password_hash=hash_password(password),
            auth_provider="local",
            is_verified=False,
        )
        user.settings = UserSettings()
        db.add(user)
        db.flush()
        token = self._create_one_time_token(db, user, "verify_email", VERIFY_TTL)
        dispatch = self._dispatch(
            user, "Verify your Smart Irrigation account", "/verify-email", token,
            "Please confirm your e-mail address by opening this link:",
        )
        tokens = None if settings.require_email_verification else self._issue_tokens(db, user)
        db.commit()
        return RegistrationResult(
            user=user, tokens=tokens, verification_required=settings.require_email_verification,
            dev_token=dispatch.dev_token,
        )

    def login(self, db: Session, email: str, password: str, user_agent: str = "") -> tuple[User, TokenPair]:
        settings = get_settings()
        user = db.scalar(select(User).where(User.email == self._normalise_email(email)))
        # Same error for unknown e-mail and wrong password (no account enumeration).
        if user is None or not verify_password(password, user.password_hash):
            raise AuthError("Incorrect e-mail or password", code="invalid_credentials")
        if not user.is_active:
            raise ForbiddenError("This account has been disabled", code="account_disabled")
        if settings.require_email_verification and not user.is_verified:
            raise ForbiddenError("Please verify your e-mail address before signing in",
                                 code="email_not_verified")
        user.last_login_at = utcnow()
        tokens = self._issue_tokens(db, user, user_agent)
        db.commit()
        return user, tokens

    def refresh(self, db: Session, refresh_token: str) -> tuple[User, TokenPair]:
        session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(refresh_token)))
        if session is None or session.revoked_at is not None or session.expires_at < utcnow():
            raise AuthError("Session expired. Please sign in again.", code="invalid_refresh_token")
        user = db.get(User, session.user_id)
        if user is None or not user.is_active:
            raise AuthError("Session expired. Please sign in again.", code="invalid_refresh_token")
        session.revoked_at = utcnow()  # rotation: every refresh token is single-use
        tokens = self._issue_tokens(db, user, session.user_agent or "")
        db.commit()
        return user, tokens

    def logout(self, db: Session, refresh_token: Optional[str], access_token: Optional[str]) -> None:
        if not refresh_token:
            return
        session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(refresh_token)))
        if session is not None and session.revoked_at is None:
            session.revoked_at = utcnow()
            db.commit()

    def authenticate(self, db: Session, access_token: str) -> User:
        try:
            payload = decode_access_token(access_token)
            user_id = uuid.UUID(payload["sub"])
        except (TokenError, KeyError, ValueError) as exc:
            raise AuthError(str(exc) or "Invalid access token", code="invalid_token") from exc
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            raise AuthError("Invalid access token", code="invalid_token")
        return user

    def verify_email(self, db: Session, token: str) -> None:
        user = self._consume_one_time_token(db, token, "verify_email")
        user.is_verified = True
        db.commit()

    def resend_verification(self, db: Session, email: str) -> TokenDispatch:
        user = db.scalar(select(User).where(User.email == self._normalise_email(email)))
        if user is None or user.is_verified:
            return TokenDispatch(emailed=False)  # do not reveal whether the account exists
        token = self._create_one_time_token(db, user, "verify_email", VERIFY_TTL)
        dispatch = self._dispatch(
            user, "Verify your Smart Irrigation account", "/verify-email", token,
            "Please confirm your e-mail address by opening this link:",
        )
        db.commit()
        return dispatch

    def request_password_reset(self, db: Session, email: str) -> TokenDispatch:
        user = db.scalar(select(User).where(User.email == self._normalise_email(email)))
        if user is None or not user.is_active:
            return TokenDispatch(emailed=False)
        token = self._create_one_time_token(db, user, "reset_password", RESET_TTL)
        dispatch = self._dispatch(
            user, "Reset your Smart Irrigation password", "/reset-password", token,
            "Use this link to choose a new password (valid for one hour):",
        )
        db.commit()
        return dispatch

    def _revoke_all_sessions(self, db: Session, user: User) -> None:
        for session in db.scalars(
            select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        ):
            session.revoked_at = utcnow()

    def reset_password(self, db: Session, token: str, new_password: str) -> None:
        try:
            validate_password_strength(new_password)
        except ValueError as exc:
            raise ServiceError(str(exc), code="weak_password") from exc
        user = self._consume_one_time_token(db, token, "reset_password")
        user.password_hash = hash_password(new_password)
        self._revoke_all_sessions(db, user)
        db.commit()

    def change_password(self, db: Session, user: User, current_password: str, new_password: str,
                        access_token: str = "") -> None:
        if not verify_password(current_password, user.password_hash):
            raise AuthError("Current password is incorrect", code="invalid_credentials")
        try:
            validate_password_strength(new_password)
        except ValueError as exc:
            raise ServiceError(str(exc), code="weak_password") from exc
        user.password_hash = hash_password(new_password)
        self._revoke_all_sessions(db, user)
        db.commit()
