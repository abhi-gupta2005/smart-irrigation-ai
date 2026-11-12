"""Domain errors. The API layer converts them into JSON error responses."""
from __future__ import annotations

from typing import Any, Optional


class ServiceError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, detail: str, *, code: Optional[str] = None, extra: Optional[dict[str, Any]] = None):
        super().__init__(detail)
        self.detail = detail
        if code:
            self.code = code
        self.extra = extra or {}


class NotFoundError(ServiceError):
    status_code = 404
    code = "not_found"


class ConflictError(ServiceError):
    status_code = 409
    code = "conflict"


class AuthError(ServiceError):
    status_code = 401
    code = "unauthorized"


class ForbiddenError(ServiceError):
    status_code = 403
    code = "forbidden"


class UnavailableError(ServiceError):
    status_code = 503
    code = "service_unavailable"


class SafetyBlockedError(ServiceError):
    """The safety engine refused an irrigation request."""

    status_code = 409
    code = "safety_blocked"
