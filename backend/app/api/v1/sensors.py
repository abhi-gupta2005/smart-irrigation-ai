"""/api/v1/sensors – live readings, history and sensor health."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.presenters import device_out
from app.config.settings import get_settings
from app.db.session import get_db
from app.models import Device, SensorReading, User, Zone, utcnow
from app.repositories.device_repository import DeviceRepository, SensorRepository
from app.repositories.farm_repository import ZoneRepository
from app.schemas.device import LiveSensorOut, SensorHistoryOut, SensorIndicator, SensorReadingOut
from app.security.deps import get_current_user
from app.services import analytics_service

router = APIRouter(prefix="/sensors", tags=["sensors"])

# sensor key in the firmware health report -> (reading attribute, label, unit)
SENSORS = [
    ("soil", "soil_moisture_pct", "Soil moisture", "%"),
    ("dht", "temperature_c", "Temperature", "°C"),
    ("dht", "humidity_pct", "Humidity", "%"),
    ("bh1750", "light_lux", "Light", "lux"),
    ("flow", "flow_lpm", "Water flow", "L/min"),
    ("tank", "tank_level_pct", "Tank level", "%"),
]


def _indicators(device: Device, reading: Optional[SensorReading], zone: Optional[Zone],
                stale: bool) -> tuple[List[SensorIndicator], List[str]]:
    health = device.sensor_health or {}
    indicators: List[SensorIndicator] = []
    abnormal: List[str] = []
    for key, attr, label, unit in SENSORS:
        value = getattr(reading, attr) if reading else None
        if reading is None:
            status, detail = "no_data", "No reading received yet."
        elif health.get(key, "ok") != "ok":
            status, detail = "fault", f"The controller reports this sensor as '{health[key]}'."
        elif value is None:
            status, detail = "fault", "No valid value in the latest reading."
        elif stale:
            status, detail = "warning", "Reading is stale."
        else:
            status, detail = "ok", ""
        if status == "ok" and zone is not None:
            if attr == "soil_moisture_pct" and value < zone.moisture_min_pct:
                status, detail = "warning", f"Below the minimum threshold of {zone.moisture_min_pct:.0f} %."
                abnormal.append(f"Soil moisture {value:.0f} % is below the minimum threshold.")
            if attr == "tank_level_pct" and value < zone.min_tank_level_pct:
                status, detail = "warning", f"Below the minimum tank level of {zone.min_tank_level_pct:.0f} %."
                abnormal.append(f"Tank level {value:.0f} % is below the minimum.")
        if status == "ok" and reading is not None and attr == "flow_lpm":
            if reading.pump_on and value < 0.3:
                status, detail = "warning", "Pump is on but no flow is measured."
                abnormal.append("Pump is running without water flow.")
            elif reading.pump_on is False and value > 0.5:
                status, detail = "warning", "Flow measured while the pump is off."
                abnormal.append("Water is flowing while the pump is off (possible leak).")
        indicators.append(SensorIndicator(sensor=attr, label=label, status=status, value=value, unit=unit,
                                          detail=detail))
    rain_status = "no_data" if reading is None else ("fault" if health.get("rain", "ok") != "ok" else "ok")
    indicators.append(SensorIndicator(
        sensor="rain_detected", label="Rain", status=rain_status,
        value=None if reading is None or reading.rain_detected is None else float(reading.rain_detected),
        detail="Rain detected." if reading and reading.rain_detected else ""))
    return indicators, abnormal


@router.get("/latest", response_model=List[LiveSensorOut])
def latest(farm_id: Optional[uuid.UUID] = Query(None), zone_id: Optional[uuid.UUID] = Query(None),
           user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Latest reading, age and per-sensor health for every device (optionally filtered)."""
    settings = get_settings()
    zone_ids = None
    if zone_id:
        zone_ids = [ZoneRepository(db).get_owned(zone_id, user.id).id]
    elif farm_id:
        zone_ids = [z.id for z in ZoneRepository(db).list_for_owner(user.id, farm_id=farm_id)]
    now = utcnow()
    out = []
    readings = SensorRepository(db)
    for device in DeviceRepository(db).list_for_owner(user.id, zone_ids):
        reading = readings.latest_for_device(device.id)
        age = (now - reading.recorded_at).total_seconds() if reading else None
        stale = age is None or age > settings.sensor_stale_after_s or device.status != "online"
        zone = db.get(Zone, device.zone_id) if device.zone_id else None
        indicators, abnormal = _indicators(device, reading, zone, stale)
        out.append(LiveSensorOut(
            device=device_out(db, device),
            reading=SensorReadingOut.model_validate(reading) if reading else None,
            reading_age_s=age, stale=stale, indicators=indicators, abnormal=abnormal))
    return out


@router.get("/history", response_model=SensorHistoryOut)
def history(device_id: Optional[uuid.UUID] = Query(None), zone_id: Optional[uuid.UUID] = Query(None),
            farm_id: Optional[uuid.UUID] = Query(None),
            start: Optional[datetime] = Query(None), end: Optional[datetime] = Query(None),
            bucket: str = Query("auto", pattern="^(auto|raw|5min|hour|day)$"),
            user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Historical readings with date/time, farm, zone and device filters (averaged per bucket)."""
    devices = DeviceRepository(db)
    if device_id:
        device_ids = [devices.get_owned(device_id, user.id).id]
    else:
        zones = analytics_service.resolve_zones(db, user, farm_id, zone_id)
        device_ids = [d.id for d in devices.list_for_owner(user.id, zone_ids=[z.id for z in zones])]
    start, end = analytics_service.default_range(start, end, days=1)
    chosen = analytics_service.choose_bucket(start, end, bucket)
    series = analytics_service.sensor_series(db, device_ids, start, end, chosen,
                                             analytics_service.user_tz(user))
    return SensorHistoryOut(start=start, end=end, **series)
