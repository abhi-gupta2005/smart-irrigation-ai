"""Application configuration. Every value comes from environment variables / backend/.env.

No secret has a usable default: in production the application refuses to start
without JWT_SECRET, and device / broker passwords are never stored in code.
"""
from __future__ import annotations

import secrets
import sys
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent

# The AI engine lives next to the backend in the monorepo (SMART_IRRIGATION_AI/ai_engine).
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"), env_file_encoding="utf-8-sig", extra="ignore"  # -sig: tolerate a BOM added by Windows editors
    )

    # --- General -----------------------------------------------------------
    app_name: str = "Smart Irrigation API"
    app_version: str = "1.0.0"
    environment: str = "development"  # development | test | production
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    frontend_url: str = "http://localhost:3000"

    # --- Database ----------------------------------------------------------
    # PostgreSQL is the target database. SQLite is supported for a zero-install
    # quick start only (see docs/INSTALLATION.md).
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'smart_irrigation_dev.db').as_posix()}"
    auto_create_tables: bool = True  # dev convenience; production uses Alembic migrations

    # --- Authentication ----------------------------------------------------
    auth_provider: str = "local"  # local | supabase
    jwt_secret: str = ""
    jwt_secret_is_ephemeral: bool = False  # set automatically in development when JWT_SECRET is empty
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    refresh_token_days: int = 14
    require_email_verification: bool = False
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""

    # --- File storage (crop images) -----------------------------------------
    storage_provider: str = "local"  # local | supabase
    local_storage_dir: str = str(BACKEND_DIR / "storage")
    supabase_storage_bucket: str = "crop-images"
    max_upload_mb: int = 8

    # --- MQTT ----------------------------------------------------------------
    mqtt_enabled: bool = False
    mqtt_host: str = "localhost"
    mqtt_port: int = 8883
    mqtt_tls: bool = True
    mqtt_ca_cert: str = ""
    mqtt_username: str = "backend"
    mqtt_password: str = ""
    mqtt_client_id: str = "smartirrigation-backend"
    mqtt_topic_root: str = "smartirrigation"
    mqtt_passwd_file: str = ""  # optional: keep the Mosquitto password file in sync

    # --- Built-in device simulator (MOCK MODE, clearly labelled in the UI) --------
    simulator_enabled: bool = False
    simulator_interval_s: float = 5.0
    simulator_time_scale: float = 60.0  # simulated seconds per real second for soil dynamics

    # --- Weather ---------------------------------------------------------------
    weather_base_url: str = "https://api.open-meteo.com/v1/forecast"
    weather_cache_minutes: int = 30
    weather_timeout_s: float = 10.0

    # --- Email (optional) ----------------------------------------------------
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True

    # --- Workers / operations ------------------------------------------------
    workers_enabled: bool = True
    device_offline_after_s: int = 120
    command_ttl_s: int = 120
    sensor_stale_after_s: int = 600
    ai_auto_interval_s: int = 300
    schedule_check_interval_s: int = 30
    rate_limit_per_minute: int = 240
    auth_rate_limit_per_minute: int = 20

    # --- AI engine -------------------------------------------------------------
    model_dir: str = str(REPO_ROOT / "ai_engine" / "models")

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if not settings.jwt_secret:
        if settings.is_production:
            raise RuntimeError("JWT_SECRET must be set in production (see backend/.env.example)")
        # Development only: an ephemeral secret, so sessions end when the server restarts.
        settings.jwt_secret = secrets.token_urlsafe(48)
        settings.jwt_secret_is_ephemeral = True
    return settings
