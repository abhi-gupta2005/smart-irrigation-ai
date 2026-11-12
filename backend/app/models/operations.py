"""Weather, AI analyses, ML predictions, irrigation events / schedules and notifications."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean, CheckConstraint, Float, ForeignKey, Index, Integer, String, Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from .base import Base, JSONType, Timestamped, UTCDateTime, UUIDPrimaryKey, in_list, utcnow
from .enums import (
    ANALYSIS_STATUSES, EVENT_STATUSES, EVENT_TRIGGERS, HEALTH_LEVELS, NOTIFICATION_SEVERITIES,
    NOTIFICATION_TYPES,
)


class WeatherRecord(Base, UUIDPrimaryKey):
    """Snapshot of current weather + forecast for a farm location."""

    __tablename__ = "weather_records"
    __table_args__ = (Index("ix_weather_records_farm_fetched", "farm_id", "fetched_at"),)

    farm_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("farms.id", ondelete="CASCADE"), nullable=False
    )
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    source: Mapped[str] = mapped_column(String(40), default="open-meteo", nullable=False)
    temperature_c: Mapped[Optional[float]] = mapped_column(Float)
    humidity_pct: Mapped[Optional[float]] = mapped_column(Float)
    wind_speed_ms: Mapped[Optional[float]] = mapped_column(Float)
    precipitation_mm: Mapped[Optional[float]] = mapped_column(Float)
    weather_code: Mapped[Optional[int]] = mapped_column(Integer)
    rain_probability_24h_pct: Mapped[Optional[float]] = mapped_column(Float)
    rain_forecast_24h_mm: Mapped[Optional[float]] = mapped_column(Float)
    et0_today_mm: Mapped[Optional[float]] = mapped_column(Float)
    daily: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    hourly: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)


class CropImage(Base, UUIDPrimaryKey):
    __tablename__ = "crop_images"
    __table_args__ = (
        CheckConstraint(in_list("captured_via", ("camera", "upload")), name="captured_via"),
        Index("ix_crop_images_owner_created", "owner_id", "created_at"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    farm_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("farms.id", ondelete="CASCADE"), index=True, nullable=False
    )
    field_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("fields.id", ondelete="CASCADE"), index=True, nullable=False
    )
    storage_provider: Mapped[str] = mapped_column(String(20), default="local", nullable=False)
    storage_path: Mapped[str] = mapped_column(String(400), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    content_type: Mapped[str] = mapped_column(String(60), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[Optional[int]] = mapped_column(Integer)
    height: Mapped[Optional[int]] = mapped_column(Integer)
    captured_via: Mapped[str] = mapped_column(String(10), default="upload", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    analyses = relationship("AIAnalysis", back_populates="image", cascade="all, delete-orphan")


class AIAnalysis(Base, UUIDPrimaryKey):
    __tablename__ = "ai_analyses"
    __table_args__ = (
        CheckConstraint(in_list("status", ANALYSIS_STATUSES), name="status"),
        CheckConstraint(in_list("overall_health", HEALTH_LEVELS), name="overall_health"),
        Index("ix_ai_analyses_owner_created", "owner_id", "created_at"),
    )

    image_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("crop_images.id", ondelete="CASCADE"), index=True, nullable=False
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(12), default="pending", nullable=False)
    overall_health: Mapped[str] = mapped_column(String(20), default="unknown", nullable=False)
    image_quality: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    crop_identification: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    health_report: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    model_versions: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    error: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
    completed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)

    image: Mapped[CropImage] = relationship(back_populates="analyses", lazy="joined")


class MLPrediction(Base, UUIDPrimaryKey):
    """Logged water-requirement prediction (inputs, outputs, model version)."""

    __tablename__ = "ml_predictions"
    __table_args__ = (Index("ix_ml_predictions_zone_created", "zone_id", "created_at"),)

    zone_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("zones.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    model_name: Mapped[str] = mapped_column(String(60), nullable=False)
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    features: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    irrigation_required: Mapped[bool] = mapped_column(Boolean, nullable=False)
    water_mm: Mapped[float] = mapped_column(Float, nullable=False)
    water_litres: Mapped[float] = mapped_column(Float, nullable=False)
    duration_s: Mapped[int] = mapped_column(Integer, nullable=False)
    interval_low_litres: Mapped[Optional[float]] = mapped_column(Float)
    interval_high_litres: Mapped[Optional[float]] = mapped_column(Float)
    confidence: Mapped[str] = mapped_column(String(10), default="low", nullable=False)
    baseline_litres: Mapped[Optional[float]] = mapped_column(Float)  # FAO-56 ETc baseline for comparison
    window_start: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
    window_end: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
    explanation: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    forecast: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    data_quality: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class IrrigationSchedule(Base, UUIDPrimaryKey, Timestamped):
    __tablename__ = "irrigation_schedules"
    __table_args__ = (
        CheckConstraint("duration_s BETWEEN 10 AND 7200", name="duration_range"),
        CheckConstraint("start_minute BETWEEN 0 AND 1439", name="start_minute_range"),
    )

    zone_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("zones.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), default="Schedule", nullable=False)
    days_of_week: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)  # 0=Mon … 6=Sun
    start_minute: Mapped[int] = mapped_column(Integer, nullable=False)  # minutes after local midnight
    duration_s: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_run_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)


class IrrigationEvent(Base, UUIDPrimaryKey):
    __tablename__ = "irrigation_events"
    __table_args__ = (
        CheckConstraint(in_list("trigger", EVENT_TRIGGERS), name="trigger"),
        CheckConstraint(in_list("status", EVENT_STATUSES), name="status"),
        Index("ix_irrigation_events_zone_requested", "zone_id", "requested_at"),
    )

    zone_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("zones.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("devices.id", ondelete="SET NULL"), index=True
    )
    command_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("device_commands.id", ondelete="SET NULL"), index=True
    )
    prediction_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("ml_predictions.id", ondelete="SET NULL")
    )
    trigger: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="requested", nullable=False)
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
    ended_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
    planned_duration_s: Mapped[Optional[int]] = mapped_column(Integer)
    planned_litres: Mapped[Optional[float]] = mapped_column(Float)
    actual_duration_s: Mapped[Optional[int]] = mapped_column(Integer)
    actual_litres: Mapped[Optional[float]] = mapped_column(Float)
    stop_reason: Mapped[Optional[str]] = mapped_column(String(60))
    decision: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)  # decision-engine audit trail
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Notification(Base, UUIDPrimaryKey):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(in_list("type", NOTIFICATION_TYPES), name="type"),
        CheckConstraint(in_list("severity", NOTIFICATION_SEVERITIES), name="severity"),
        Index("ix_notifications_user_created", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    farm_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, ForeignKey("farms.id", ondelete="CASCADE"))
    zone_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, ForeignKey("zones.id", ondelete="CASCADE"))
    device_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("devices.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(10), default="info", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    data: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    emailed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
