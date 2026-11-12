"""Users, sessions, one-time auth tokens and per-user settings."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from .base import Base, JSONType, Timestamped, UTCDateTime, UUIDPrimaryKey, in_list, utcnow
from .enums import AUTH_TOKEN_PURPOSES


class User(Base, UUIDPrimaryKey, Timestamped):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint(in_list("auth_provider", ("local", "supabase")), name="auth_provider"),)

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(32))
    password_hash: Mapped[Optional[str]] = mapped_column(String(255))
    auth_provider: Mapped[str] = mapped_column(String(20), default="local", nullable=False)
    external_id: Mapped[Optional[str]] = mapped_column(String(64), unique=True)  # Supabase auth.users.id
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)

    settings: Mapped[Optional["UserSettings"]] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


class UserSession(Base, UUIDPrimaryKey):
    """Refresh-token session (local auth provider). Only a SHA-256 hash is stored."""

    __tablename__ = "user_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_agent: Mapped[Optional[str]] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)


class AuthToken(Base, UUIDPrimaryKey):
    """Single-use e-mail verification / password-reset token (hash only)."""

    __tablename__ = "auth_tokens"
    __table_args__ = (CheckConstraint(in_list("purpose", AUTH_TOKEN_PURPOSES), name="purpose"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)


class UserSettings(Base, UUIDPrimaryKey, Timestamped):
    __tablename__ = "user_settings"
    __table_args__ = (
        CheckConstraint("dashboard_refresh_s BETWEEN 2 AND 300", name="refresh_range"),
        CheckConstraint("high_temperature_c BETWEEN 0 AND 60", name="high_temp_range"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata", nullable=False)
    email_notifications: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # {"low_soil_moisture": {"in_app": true, "email": false}, ...}; missing keys fall back to defaults
    notification_prefs: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    high_temperature_c: Mapped[float] = mapped_column(default=40.0, nullable=False)
    dashboard_refresh_s: Mapped[int] = mapped_column(Integer, default=5, nullable=False)

    user: Mapped[User] = relationship(back_populates="settings")
