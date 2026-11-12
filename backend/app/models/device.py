"""ESP32 devices, their sensor readings and the commands sent to them."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Float, ForeignKey, Index, Integer, String, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from .base import Base, JSONType, Timestamped, UTCDateTime, UUIDPrimaryKey, in_list, utcnow
from .enums import COMMAND_STATUSES, COMMAND_TYPES, DEVICE_OPERATING_MODES, DEVICE_STATUSES


class Device(Base, UUIDPrimaryKey, Timestamped):
    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint(in_list("status", DEVICE_STATUSES), name="status"),
        CheckConstraint(in_list("operating_mode", DEVICE_OPERATING_MODES), name="operating_mode"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    zone_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("zones.id", ondelete="SET NULL"), index=True
    )
    # Public identifier used in MQTT topics and as the MQTT username, e.g. "esp32-3fa9c1d2"
    device_uid: Mapped[str] = mapped_column(String(40), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    secret_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    firmware_version: Mapped[Optional[str]] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(10), default="unknown", nullable=False)
    operating_mode: Mapped[str] = mapped_column(String(20), default="cloud", nullable=False)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45))
    rssi: Mapped[Optional[int]] = mapped_column(Integer)
    uptime_s: Mapped[Optional[int]] = mapped_column(BigInteger)
    # {"soil": "ok", "dht": "fault", ...} as reported by the firmware
    sensor_health: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    pump_on: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    estop_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    zone = relationship("Zone", lazy="joined")


class SensorReading(Base, UUIDPrimaryKey):
    __tablename__ = "sensor_readings"
    __table_args__ = (
        UniqueConstraint("device_id", "recorded_at", "seq", name="uq_sensor_readings_device_time_seq"),
        Index("ix_sensor_readings_device_recorded", "device_id", "recorded_at"),
        Index("ix_sensor_readings_zone_recorded", "zone_id", "recorded_at"),
        CheckConstraint(
            "soil_moisture_pct IS NULL OR soil_moisture_pct BETWEEN 0 AND 100", name="soil_moisture_range"
        ),
        CheckConstraint("humidity_pct IS NULL OR humidity_pct BETWEEN 0 AND 100", name="humidity_range"),
        CheckConstraint(
            "tank_level_pct IS NULL OR tank_level_pct BETWEEN 0 AND 100", name="tank_level_range"
        ),
        CheckConstraint(
            "temperature_c IS NULL OR temperature_c BETWEEN -40 AND 85", name="temperature_range"
        ),
        CheckConstraint("flow_lpm IS NULL OR flow_lpm >= 0", name="flow_non_negative"),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    zone_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, ForeignKey("zones.id", ondelete="SET NULL"))
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)  # device clock (UTC)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    seq: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    soil_moisture_pct: Mapped[Optional[float]] = mapped_column(Float)
    temperature_c: Mapped[Optional[float]] = mapped_column(Float)
    humidity_pct: Mapped[Optional[float]] = mapped_column(Float)
    light_lux: Mapped[Optional[float]] = mapped_column(Float)
    rain_detected: Mapped[Optional[bool]] = mapped_column(Boolean)
    rain_level_pct: Mapped[Optional[float]] = mapped_column(Float)
    flow_lpm: Mapped[Optional[float]] = mapped_column(Float)
    total_litres: Mapped[Optional[float]] = mapped_column(Float)  # cumulative flow-meter counter
    tank_level_pct: Mapped[Optional[float]] = mapped_column(Float)
    pump_on: Mapped[Optional[bool]] = mapped_column(Boolean)
    valve_open: Mapped[Optional[bool]] = mapped_column(Boolean)

    is_buffered: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # replayed after offline period
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # MOCK data, never real


class DeviceCommand(Base, UUIDPrimaryKey):
    """A command published to smartirrigation/{device_uid}/commands. ``id`` is the command_id."""

    __tablename__ = "device_commands"
    __table_args__ = (
        CheckConstraint(in_list("command_type", COMMAND_TYPES), name="command_type"),
        CheckConstraint(in_list("status", COMMAND_STATUSES), name="status"),
        Index("ix_device_commands_device_issued", "device_id", "issued_at"),
        Index("ix_device_commands_status", "status"),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    zone_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, ForeignKey("zones.id", ondelete="SET NULL"))
    issued_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL")
    )
    issued_by: Mapped[str] = mapped_column(String(20), default="user", nullable=False)  # user|schedule|ai|system
    command_type: Mapped[str] = mapped_column(String(24), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="pending", nullable=False)
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    sent_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
    acked_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
    completed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
    reason: Mapped[Optional[str]] = mapped_column(String(120))
    result: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
