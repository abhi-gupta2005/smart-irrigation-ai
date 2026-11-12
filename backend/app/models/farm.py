"""Farms, fields, irrigation zones, the crop catalogue and crop records."""
from __future__ import annotations

import uuid
from datetime import date
from typing import List, Optional

from sqlalchemy import Boolean, CheckConstraint, Date, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from .base import Base, Timestamped, UUIDPrimaryKey, in_list
from .enums import GROWTH_STAGES, IRRIGATION_MODES, SOIL_TYPES


class Farm(Base, UUIDPrimaryKey, Timestamped):
    __tablename__ = "farms"
    __table_args__ = (
        CheckConstraint("latitude IS NULL OR latitude BETWEEN -90 AND 90", name="latitude_range"),
        CheckConstraint("longitude IS NULL OR longitude BETWEEN -180 AND 180", name="longitude_range"),
        CheckConstraint("area_ha IS NULL OR area_ha > 0", name="area_positive"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    location_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    latitude: Mapped[Optional[float]] = mapped_column(Float)
    longitude: Mapped[Optional[float]] = mapped_column(Float)
    elevation_m: Mapped[Optional[float]] = mapped_column(Float)
    area_ha: Mapped[Optional[float]] = mapped_column(Float)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata", nullable=False)

    fields: Mapped[List["Field"]] = relationship(
        back_populates="farm", cascade="all, delete-orphan", order_by="Field.created_at"
    )


class Field(Base, UUIDPrimaryKey, Timestamped):
    __tablename__ = "fields"
    __table_args__ = (
        CheckConstraint("area_m2 > 0", name="area_positive"),
        CheckConstraint(in_list("soil_type", SOIL_TYPES), name="soil_type"),
    )

    farm_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("farms.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    area_m2: Mapped[float] = mapped_column(Float, nullable=False)
    soil_type: Mapped[str] = mapped_column(String(20), default="loam", nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    farm: Mapped[Farm] = relationship(back_populates="fields")
    zones: Mapped[List["Zone"]] = relationship(
        back_populates="field", cascade="all, delete-orphan", order_by="Zone.created_at"
    )
    crop_records: Mapped[List["CropRecord"]] = relationship(
        back_populates="field", cascade="all, delete-orphan", order_by="CropRecord.planting_date.desc()"
    )


class Crop(Base, UUIDPrimaryKey, Timestamped):
    """Crop catalogue (FAO-56 parameters). Seeded from ai_engine.data_processing.agronomy."""

    __tablename__ = "crops"
    __table_args__ = (
        CheckConstraint("kc_ini > 0 AND kc_mid > 0 AND kc_end > 0", name="kc_positive"),
        CheckConstraint("depletion_fraction > 0 AND depletion_fraction < 1", name="depletion_range"),
    )

    name: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    kc_ini: Mapped[float] = mapped_column(Float, nullable=False)
    kc_mid: Mapped[float] = mapped_column(Float, nullable=False)
    kc_end: Mapped[float] = mapped_column(Float, nullable=False)
    stage_days_initial: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_days_development: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_days_mid: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_days_late: Mapped[int] = mapped_column(Integer, nullable=False)
    root_depth_max_m: Mapped[float] = mapped_column(Float, nullable=False)
    depletion_fraction: Mapped[float] = mapped_column(Float, nullable=False)


class CropRecord(Base, UUIDPrimaryKey, Timestamped):
    """A crop planted on a field (one active record per field at a time)."""

    __tablename__ = "crop_records"
    __table_args__ = (
        CheckConstraint(
            "growth_stage IS NULL OR " + in_list("growth_stage", GROWTH_STAGES), name="growth_stage"
        ),
    )

    field_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("fields.id", ondelete="CASCADE"), index=True, nullable=False
    )
    crop_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("crops.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    planting_date: Mapped[date] = mapped_column(Date, nullable=False)
    # NULL = derive the stage automatically from planting date and FAO-56 stage lengths.
    growth_stage: Mapped[Optional[str]] = mapped_column(String(20))
    expected_harvest_date: Mapped[Optional[date]] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    field: Mapped[Field] = relationship(back_populates="crop_records")
    crop: Mapped[Crop] = relationship(lazy="joined")


class Zone(Base, UUIDPrimaryKey, Timestamped):
    """An irrigation zone: one valve / pump circuit with its own thresholds and safety limits."""

    __tablename__ = "zones"
    __table_args__ = (
        CheckConstraint("area_m2 > 0", name="area_positive"),
        CheckConstraint(in_list("irrigation_mode", IRRIGATION_MODES), name="irrigation_mode"),
        CheckConstraint("moisture_min_pct BETWEEN 0 AND 100", name="moisture_min_range"),
        CheckConstraint("moisture_target_pct BETWEEN 0 AND 100", name="moisture_target_range"),
        CheckConstraint("moisture_min_pct < moisture_target_pct", name="moisture_order"),
        CheckConstraint("max_duration_s BETWEEN 10 AND 7200", name="max_duration_range"),
        CheckConstraint("max_litres_per_event > 0", name="max_litres_positive"),
        CheckConstraint("max_daily_litres > 0", name="max_daily_positive"),
        CheckConstraint("min_tank_level_pct BETWEEN 0 AND 100", name="min_tank_range"),
        CheckConstraint("flow_rate_lpm > 0", name="flow_rate_positive"),
        CheckConstraint(
            "application_efficiency > 0 AND application_efficiency <= 1", name="efficiency_range"
        ),
    )

    field_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("fields.id", ondelete="CASCADE"), index=True, nullable=False
    )
    crop_record_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("crop_records.id", ondelete="SET NULL")
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    area_m2: Mapped[float] = mapped_column(Float, nullable=False)
    irrigation_mode: Mapped[str] = mapped_column(String(20), default="manual", nullable=False)

    # User-defined agronomic thresholds (sensor %)
    moisture_min_pct: Mapped[float] = mapped_column(Float, default=30.0, nullable=False)
    moisture_target_pct: Mapped[float] = mapped_column(Float, default=55.0, nullable=False)

    # Safety limits enforced by the backend safety engine AND mirrored on the ESP32
    max_duration_s: Mapped[int] = mapped_column(Integer, default=900, nullable=False)
    max_litres_per_event: Mapped[float] = mapped_column(Float, default=150.0, nullable=False)
    max_daily_litres: Mapped[float] = mapped_column(Float, default=500.0, nullable=False)
    min_tank_level_pct: Mapped[float] = mapped_column(Float, default=15.0, nullable=False)
    min_interval_minutes: Mapped[int] = mapped_column(Integer, default=60, nullable=False)

    # Rain deferral
    rain_defer_probability_pct: Mapped[float] = mapped_column(Float, default=60.0, nullable=False)
    rain_defer_mm: Mapped[float] = mapped_column(Float, default=3.0, nullable=False)

    # Hydraulics
    flow_rate_lpm: Mapped[float] = mapped_column(Float, default=8.0, nullable=False)
    application_efficiency: Mapped[float] = mapped_column(Float, default=0.85, nullable=False)
    valve_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Optional comparison baseline for water-saving reports: average litres/day this zone used
    # under the previous (conventional) irrigation practice. Savings are only reported when set.
    baseline_daily_litres: Mapped[Optional[float]] = mapped_column(Float)

    field: Mapped[Field] = relationship(back_populates="zones")
    crop_record: Mapped[Optional[CropRecord]] = relationship(lazy="joined")
