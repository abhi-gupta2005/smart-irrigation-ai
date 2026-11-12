"""Authentication and user schemas."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Dict, Optional

from pydantic import BaseModel, EmailStr, Field

from .common import ORMModel


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=4096)


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = Field(default=None, max_length=4096)


class EmailRequest(BaseModel):
    email: EmailStr


class TokenRequest(BaseModel):
    token: str = Field(min_length=10, max_length=4096)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=4096)
    new_password: str = Field(min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserOut(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str
    phone: Optional[str] = None
    is_verified: bool
    auth_provider: str
    created_at: datetime
    last_login_at: Optional[datetime] = None


class UserUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=32)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class RegisterResponse(BaseModel):
    user: UserOut
    tokens: Optional[TokenResponse] = None
    verification_required: bool
    email_sent: bool
    dev_verification_token: Optional[str] = Field(
        default=None, description="Development only: returned when no SMTP server is configured.")


class DispatchResponse(BaseModel):
    message: str
    dev_token: Optional[str] = Field(
        default=None, description="Development only: returned when no SMTP server is configured.")


class NotificationPref(BaseModel):
    label: str = ""
    in_app: bool = True
    email: bool = False


class UserSettingsOut(BaseModel):
    timezone: str
    email_notifications: bool
    email_delivery_configured: bool
    high_temperature_c: float
    dashboard_refresh_s: int
    notification_prefs: Dict[str, NotificationPref]


class UserSettingsUpdate(BaseModel):
    timezone: Optional[str] = Field(default=None, max_length=64)
    email_notifications: Optional[bool] = None
    high_temperature_c: Optional[float] = Field(default=None, ge=0, le=60)
    dashboard_refresh_s: Optional[int] = Field(default=None, ge=2, le=300)
    notification_prefs: Optional[Dict[str, NotificationPref]] = None
