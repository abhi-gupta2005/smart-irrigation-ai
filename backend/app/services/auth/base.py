"""Authentication provider interface.

Two implementations exist:
* ``LocalAuthProvider``    – self-contained e-mail/password auth (default, fully tested).
* ``SupabaseAuthProvider`` – delegates to Supabase Auth (GoTrue). Activated with
  AUTH_PROVIDER=supabase + SUPABASE_URL + SUPABASE_ANON_KEY (see docs/INSTALLATION.md).

The REST API and the frontend are identical for both providers.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol

from sqlalchemy.orm import Session

from app.models import User


@dataclass
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str = "bearer"


@dataclass
class RegistrationResult:
    user: User
    tokens: Optional[TokenPair]
    verification_required: bool
    dev_token: Optional[str] = None  # only returned in development when no SMTP server is configured


@dataclass
class TokenDispatch:
    """Outcome of sending a verification / reset e-mail."""

    emailed: bool
    dev_token: Optional[str] = None


class AuthProvider(Protocol):
    name: str

    def register(self, db: Session, email: str, password: str, full_name: str) -> RegistrationResult: ...
    def login(self, db: Session, email: str, password: str, user_agent: str = "") -> tuple[User, TokenPair]: ...
    def refresh(self, db: Session, refresh_token: str) -> tuple[User, TokenPair]: ...
    def logout(self, db: Session, refresh_token: Optional[str], access_token: Optional[str]) -> None: ...
    def authenticate(self, db: Session, access_token: str) -> User: ...
    def verify_email(self, db: Session, token: str) -> None: ...
    def resend_verification(self, db: Session, email: str) -> TokenDispatch: ...
    def request_password_reset(self, db: Session, email: str) -> TokenDispatch: ...
    def reset_password(self, db: Session, token: str, new_password: str) -> None: ...
    def change_password(self, db: Session, user: User, current_password: str, new_password: str,
                        access_token: str = "") -> None: ...
