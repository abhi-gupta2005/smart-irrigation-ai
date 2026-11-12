"""In-memory sliding-window rate limiting (per client IP, stricter for /auth routes).

Suitable for a single backend instance. Behind several replicas replace the
store with Redis (documented in docs/DECISIONS.md).
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.config.settings import get_settings


class SlidingWindowLimiter:
    def __init__(self, window_s: float = 60.0) -> None:
        self.window_s = window_s
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window_s:
                hits.popleft()
            if len(hits) >= limit:
                return False, max(1, int(self.window_s - (now - hits[0])))
            hits.append(now)
            if len(self._hits) > 10_000:  # bound memory
                for k in [k for k, v in self._hits.items() if not v]:
                    self._hits.pop(k, None)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        path = request.url.path
        if not path.startswith(settings.api_v1_prefix) or request.method == "OPTIONS":
            return await call_next(request)
        client = request.client.host if request.client else "unknown"
        sensitive = path.startswith(f"{settings.api_v1_prefix}/auth/") and request.method == "POST"
        key = f"{'auth' if sensitive else 'api'}:{client}"
        limit = settings.auth_rate_limit_per_minute if sensitive else settings.rate_limit_per_minute
        allowed, retry_after = limiter.allow(key, limit)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please slow down.", "code": "rate_limited"},
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)
