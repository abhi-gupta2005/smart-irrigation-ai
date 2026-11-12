"""Validation schemas for every MQTT payload (shared contract with the firmware).

Policy for sensor values: a value that is missing, NaN or outside the physical range
of the sensor is stored as NULL and reported in ``invalid_fields`` instead of
rejecting the whole message – one faulty probe must not hide the other readings.
"""
from __future__ import annotations

import math
import uuid
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

# field -> (min, max) physical limits
SENSOR_RANGES: Dict[str, tuple[float, float]] = {
    "soil_moisture": (0.0, 100.0),
    "temperature": (-40.0, 85.0),
    "humidity": (0.0, 100.0),
    "light": (0.0, 200_000.0),
    "rain_level": (0.0, 100.0),
    "flow_lpm": (0.0, 200.0),
    "total_litres": (0.0, 1e9),
    "tank_level": (0.0, 100.0),
}


class TelemetryPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    v: int = 1
    device_id: str = Field(pattern=r"^[A-Za-z0-9_-]{3,40}$")
    farm_id: Optional[str] = None
    zone_id: Optional[str] = None
    ts: Optional[int] = None  # unix seconds (UTC); 0 / missing when the device clock is not synced
    seq: int = Field(default=0, ge=0)
    soil_moisture: Optional[float] = None
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    light: Optional[float] = None
    rain: Optional[bool] = None
    rain_level: Optional[float] = None
    flow_lpm: Optional[float] = None
    total_litres: Optional[float] = None
    tank_level: Optional[float] = None
    pump: Optional[bool] = None
    valve: Optional[bool] = None
    buffered: bool = False
    sim: bool = False
    invalid_fields: List[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _sanitise_sensor_values(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        data = dict(data)
        invalid: List[str] = []
        for name, (lo, hi) in SENSOR_RANGES.items():
            value = data.get(name)
            if value is None:
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                number = math.nan
            if isinstance(value, bool) or math.isnan(number) or math.isinf(number) or not lo <= number <= hi:
                invalid.append(name)
                data[name] = None
            else:
                data[name] = number
        data["invalid_fields"] = invalid
        return data


class StatusPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    device_id: str = Field(pattern=r"^[A-Za-z0-9_-]{3,40}$")
    state: Literal["online", "offline"]
    fw: Optional[str] = Field(default=None, max_length=32)
    ip: Optional[str] = Field(default=None, max_length=45)
    rssi: Optional[int] = Field(default=None, ge=-130, le=0)
    uptime_s: Optional[int] = Field(default=None, ge=0)
    sensors: Dict[str, str] = Field(default_factory=dict)
    mode: Optional[Literal["cloud", "offline_failsafe"]] = None
    estop: Optional[bool] = None
    pump: Optional[bool] = None
    sim: bool = False
    ts: Optional[int] = None


class AckPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    command_id: uuid.UUID
    device_id: str = Field(pattern=r"^[A-Za-z0-9_-]{3,40}$")
    status: Literal["accepted", "completed", "rejected", "failed"]
    reason: Optional[str] = Field(default=None, max_length=120)
    litres: Optional[float] = Field(default=None, ge=0, le=1e6)
    duration_s: Optional[int] = Field(default=None, ge=0, le=86_400)
    ts: Optional[int] = None


class AlertPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    device_id: str = Field(pattern=r"^[A-Za-z0-9_-]{3,40}$")
    code: str = Field(min_length=2, max_length=40)
    severity: Literal["info", "warning", "critical"] = "warning"
    message: str = Field(default="", max_length=300)
    value: Optional[float] = None
    litres: Optional[float] = Field(default=None, ge=0)
    duration_s: Optional[int] = Field(default=None, ge=0)
    ts: Optional[int] = None


class CommandPayload(BaseModel):
    """Cloud -> device. ``expires_at`` lets the device drop stale commands after a reconnect."""

    command_id: uuid.UUID
    type: str
    zone_id: Optional[str] = None
    valve: int = 0
    duration_s: Optional[int] = None
    max_litres: Optional[float] = None
    config: Optional[Dict[str, float]] = None
    issued_at: int
    expires_at: int

    def to_wire(self) -> dict:
        data = self.model_dump(mode="json", exclude_none=True)
        return data
