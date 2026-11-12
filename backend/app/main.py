"""FastAPI application factory.

Run (development):   uvicorn app.main:app --reload --port 8000      (from the backend/ folder)
API documentation:   http://localhost:8000/docs      OpenAPI: /openapi.json
"""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.config.logging import configure_logging
from app.config.settings import get_settings
from app.db import session as db_session
from app.db.seed import seed_crops
from app.models import Base
from app.mqtt.bus import get_bus
from app.security.rate_limit import RateLimitMiddleware
from app.services.errors import ServiceError
from app.simulator.manager import get_simulator
from app.workers.scheduler import get_scheduler

log = logging.getLogger("app")

DESCRIPTION = """
Smart Irrigation with ML-based Water Prediction – REST API.

* **Authentication** – `POST /api/v1/auth/login` returns a bearer token; click *Authorize*.
* **Devices** talk MQTT (`smartirrigation/{device_id}/…`), not REST – see docs/MQTT.md.
* **Mock mode** – when `SIMULATOR_ENABLED=true`, simulated devices produce data that is always
  flagged `is_simulated`.
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.jwt_secret_is_ephemeral:
        log.warning("JWT_SECRET is not set: using a temporary secret. Sessions end when the server restarts.")
    if settings.auto_create_tables:
        Base.metadata.create_all(db_session.engine)
    with db_session.session_scope() as db:
        added = seed_crops(db)
        if added:
            log.info("Seeded %d crops into the catalogue", added)
    bus = get_bus()
    bus.start()
    if settings.simulator_enabled:
        get_simulator().start()
    if settings.workers_enabled:
        get_scheduler().start()
    log.info("%s %s started (env=%s, auth=%s, mqtt=%s, simulator=%s)", settings.app_name,
             settings.app_version, settings.environment, settings.auth_provider, settings.mqtt_enabled,
             settings.simulator_enabled)
    try:
        yield
    finally:
        if settings.workers_enabled:
            get_scheduler().stop()
        if settings.simulator_enabled:
            get_simulator().stop()
        bus.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=settings.app_version, description=DESCRIPTION,
                  lifespan=lifespan, openapi_url="/openapi.json", docs_url="/docs", redoc_url="/redoc")
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"], expose_headers=["Content-Disposition"],
    )

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        request_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            log.exception("Unhandled error [%s] %s %s", request_id, request.method, request.url.path)
            return JSONResponse(status_code=500, content={"detail": "Internal server error",
                                                          "code": "internal_error", "request_id": request_id})
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        response.headers["X-Request-ID"] = request_id
        if request.url.path.startswith(settings.api_v1_prefix):
            level = logging.WARNING if response.status_code >= 500 else logging.DEBUG
            if response.status_code >= 400 or elapsed_ms > 1000:
                level = max(level, logging.INFO)
            log.log(level, "[%s] %s %s -> %s (%.0f ms)", request_id, request.method, request.url.path,
                    response.status_code, elapsed_ms)
        return response

    @app.exception_handler(ServiceError)
    async def service_error_handler(request: Request, exc: ServiceError):
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse(status_code=exc.status_code,
                            content={"detail": exc.detail, "code": exc.code, **exc.extra}, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        errors = [{"field": ".".join(str(p) for p in e["loc"][1:]) or str(e["loc"][0]), "message": e["msg"]}
                  for e in exc.errors()]
        first = errors[0] if errors else {"field": "", "message": "Invalid request"}
        detail = f"{first['field']}: {first['message']}" if first["field"] else first["message"]
        return JSONResponse(status_code=422, content={"detail": detail, "code": "validation_error",
                                                      "errors": errors})

    @app.get("/health", tags=["system"])
    def health():
        return {"status": "ok", "version": settings.app_version}

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
