"""Device, sensor and command schemas."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from .common import ORMModel


class DeviceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    zone_id: Optional[uuid.UUID] = None
    simulated: bool = Field(default=False, description="Create a built-in simulated device (mock mode only).")


class DeviceUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    zone_id: Optional[uuid.UUID] = None
    unassign: bool = False


class DeviceOut(ORMModel):
    id: uuid.UUID
    device_uid: str
    name: str
    zone_id: Optional[uuid.UUID] = None
    zone_name: Optional[str] = None
    farm_id: Optional[uuid.UUID] = None
    farm_name: Optional[str] = None
    status: str
    operating_mode: str
    firmware_version: Optional[str] = None
    last_seen_at: Optional[datetime] = None
    ip_address: Optional[str] = None
    rssi: Optional[int] = None
    uptime_s: Optional[int] = None
    sensor_health: Dict[str, str] = {}
    pump_on: bool
    estop_active: bool
    is_simulated: bool
    created_at: datetime


class MqttConnectionInfo(BaseModel):
    host: str
    port: int
    tls: bool
    username: str
    client_id: str
    topics: Dict[str, str]


class DeviceCredentials(BaseModel):
    """Returned exactly once – the secret is stored only as a hash."""

    device: DeviceOut
    device_secret: str
    mqtt: MqttConnectionInfo
    broker_sync: str
    firmware_config: Dict[str, str]


class CommandOut(ORMModel):
    id: uuid.UUID
    device_id: uuid.UUID
    zone_id: Optional[uuid.UUID] = None
    command_type: str
    issued_by: str
    payload: dict
    status: str
    issued_at: datetime
    expires_at: datetime
    sent_at: Optional[datetime] = None
    acked_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    reason: Optional[str] = None
    result: dict = {}


class DiagnosticItem(BaseModel):
    check: str
    status: str  # ok | warning | problem | info
    detail: str
    suggestion: Optional[str] = None


class DeviceDiagnostics(BaseModel):
    device_id: uuid.UUID
    generated_at: datetime
    items: List[DiagnosticItem]


class SensorReadingOut(ORMModel):
    id: uuid.UUID
    device_id: uuid.UUID
    zone_id: Optional[uuid.UUID] = None
    recorded_at: datetime
    received_at: datetime
    soil_moisture_pct: Optional[float] = None
    temperature_c: Optional[float] = None
    humidity_pct: Optional[float] = None
    light_lux: Optional[float] = None
    rain_detected: Optional[bool] = None
    rain_level_pct: Optional[float] = None
    flow_lpm: Optional[float] = None
    total_litres: Optional[float] = None
    tank_level_pct: Optional[float] = None
    pump_on: Optional[bool] = None
    valve_open: Optional[bool] = None
    is_buffered: bool
    is_simulated: bool


class SensorIndicator(BaseModel):
    sensor: str
    label: str
    status: str  # ok | warning | fault | no_data
    value: Optional[float] = None
    unit: str = ""
    detail: str = ""


class LiveSensorOut(BaseModel):
    device: DeviceOut
    reading: Optional[SensorReadingOut] = None
    reading_age_s: Optional[float] = None
    stale: bool
    indicators: List[SensorIndicator]
    abnormal: List[str]


class SensorHistoryOut(BaseModel):
    bucket: str
    points: List[dict]
    rows: int
    contains_simulated_data: bool
    start: datetime
    end: datetime
