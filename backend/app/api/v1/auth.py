"""/api/v1/auth – registration, sessions, profile and user settings."""
from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.presenters import settings_out
from app.db.session import get_db
from app.models import User, UserSettings
from app.models.enums import NOTIFICATION_TYPES
from app.schemas.auth import (
    ChangePasswordRequest, DispatchResponse, EmailRequest, LoginRequest, LogoutRequest, RefreshRequest,
    RegisterRequest, RegisterResponse, ResetPasswordRequest, TokenRequest, TokenResponse, UserOut,
    UserSettingsOut, UserSettingsUpdate, UserUpdate,
)
from app.schemas.common import Message
from app.security.deps import bearer_scheme, get_access_token, get_current_user
from app.services.auth import TokenPair, get_auth_provider
from app.services.errors import ServiceError

router = APIRouter(prefix="/auth", tags=["auth"])

GENERIC_DISPATCH = "If an account exists for this address, an e-mail with further instructions has been sent."


def _token_response(user: User, tokens: TokenPair) -> TokenResponse:
    return TokenResponse(access_token=tokens.access_token, refresh_token=tokens.refresh_token,
                         expires_in=tokens.expires_in, user=UserOut.model_validate(user))


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    result = get_auth_provider().register(db, body.email, body.password, body.full_name)
    return RegisterResponse(
        user=UserOut.model_validate(result.user),
        tokens=_token_response(result.user, result.tokens) if result.tokens else None,
        verification_required=result.verification_required,
        email_sent=result.dev_token is None,
        dev_verification_token=result.dev_token,
    )


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user, tokens = get_auth_provider().login(db, body.email, body.password,
                                             request.headers.get("user-agent", ""))
    return _token_response(user, tokens)


@router.post("/refresh", response_model=TokenResponse)
def refresh(body: RefreshRequest, db: Session = Depends(get_db)):
    user, tokens = get_auth_provider().refresh(db, body.refresh_token)
    return _token_response(user, tokens)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(body: LogoutRequest, db: Session = Depends(get_db), credentials=Depends(bearer_scheme)):
    get_auth_provider().logout(db, body.refresh_token, credentials.credentials if credentials else None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: UserUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.full_name is not None:
        user.full_name = body.full_name.strip()
    if body.phone is not None:
        user.phone = body.phone.strip() or None
    db.commit()
    return user


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: ChangePasswordRequest, user: User = Depends(get_current_user),
                    token: str = Depends(get_access_token), db: Session = Depends(get_db)):
    get_auth_provider().change_password(db, user, body.current_password, body.new_password, token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/verify-email", response_model=Message)
def verify_email(body: TokenRequest, db: Session = Depends(get_db)):
    get_auth_provider().verify_email(db, body.token)
    return Message(message="E-mail address verified. You can sign in now.")


@router.post("/resend-verification", response_model=DispatchResponse)
def resend_verification(body: EmailRequest, db: Session = Depends(get_db)):
    dispatch = get_auth_provider().resend_verification(db, body.email)
    return DispatchResponse(message=GENERIC_DISPATCH, dev_token=dispatch.dev_token)


@router.post("/forgot-password", response_model=DispatchResponse)
def forgot_password(body: EmailRequest, db: Session = Depends(get_db)):
    dispatch = get_auth_provider().request_password_reset(db, body.email)
    return DispatchResponse(message=GENERIC_DISPATCH, dev_token=dispatch.dev_token)


@router.post("/reset-password", response_model=Message)
def reset_password(body: ResetPasswordRequest, db: Session = Depends(get_db)):
    get_auth_provider().reset_password(db, body.token, body.new_password)
    return Message(message="Password updated. Please sign in with the new password.")


def _settings(db: Session, user: User) -> UserSettings:
    if user.settings is None:
        user.settings = UserSettings()
        db.commit()
    return user.settings


@router.get("/settings", response_model=UserSettingsOut)
def get_user_settings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return settings_out(_settings(db, user))


@router.put("/settings", response_model=UserSettingsOut)
def update_user_settings(body: UserSettingsUpdate, user: User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    settings = _settings(db, user)
    if body.timezone is not None:
        try:
            ZoneInfo(body.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ServiceError(f"Unknown timezone '{body.timezone}'", code="invalid_timezone") from exc
        settings.timezone = body.timezone
    if body.email_notifications is not None:
        settings.email_notifications = body.email_notifications
    if body.high_temperature_c is not None:
        settings.high_temperature_c = body.high_temperature_c
    if body.dashboard_refresh_s is not None:
        settings.dashboard_refresh_s = body.dashboard_refresh_s
    if body.notification_prefs is not None:
        unknown = set(body.notification_prefs) - set(NOTIFICATION_TYPES)
        if unknown:
            raise ServiceError(f"Unknown notification types: {', '.join(sorted(unknown))}",
                               code="invalid_notification_type")
        merged = dict(settings.notification_prefs or {})
        for key, pref in body.notification_prefs.items():
            merged[key] = {"in_app": pref.in_app, "email": pref.email}
        settings.notification_prefs = merged
    db.commit()
    return settings_out(settings)
