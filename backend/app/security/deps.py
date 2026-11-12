"""FastAPI security dependencies: resolve the authenticated user for a request."""
from __future__ import annotations

from typing import Optional

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import User
from app.services.auth import get_auth_provider
from app.services.errors import AuthError

bearer_scheme = HTTPBearer(auto_error=False, description="Access token returned by /auth/login")


def get_access_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> str:
    if credentials is None or not credentials.credentials:
        raise AuthError("Authentication required", code="not_authenticated")
    return credentials.credentials


def get_current_user(
    token: str = Depends(get_access_token), db: Session = Depends(get_db)
) -> User:
    return get_auth_provider().authenticate(db, token)
