"""Dashboard aggregates and analytics. Every figure is computed from stored rows; simulated
data is carried through with an explicit flag so the UI can label it."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AIAnalysis, CropImage, Device, Farm, Field, IrrigationEvent, MLPrediction, SensorReading, User, Zone,
    utcnow,
)
from app.repositories.device_repository import DeviceRepository, SensorRepository
from app.repositories.farm_repository import FarmRepository, ZoneRepository
from app.repositories.operations_repository import (
    AnalysisRepository, IrrigationRepository, NotificationRepository, PredictionRepository,
    WeatherRepository,
)
from app.services import weather_service
from app.services.irrigation_service import local_day_start

SENSOR_FIELDS = ("soil_moisture_pct", "temperature_c", "humidity_pct", "light_lux", "tank_level_pct", "flow_lpm")
MIN_DAYS_FOR_SAVINGS = 7


def user_tz(user: User) -> ZoneInfo:
    name = user.settings.timezone if user.settings else "Asia/Kolkata"
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def resolve_zones(db: Session, user: User, farm_id: Optional[uuid.UUID] = None,
                  zone_id: Optional[uuid.UUID] = None) -> List[Zone]:
    repo = ZoneRepository(db)
    if zone_id:
        return [repo.get_owned(zone_id, user.id)]
    return repo.list_for_owner(user.id, farm_id=farm_id)


def default_range(start: Optional[datetime], end: Optional[datetime], days: int = 7) -> tuple[datetime, datetime]:
    end = end or utcnow()
    start = start or end - timedelta(days=days)
    if start >= end:
        start = end - timedelta(days=days)
    return start, end


# ---------------------------------------------------------------------- dashboard
def dashboard(db: Session, user: User) -> dict:
    now = utcnow()
    farms = FarmRepository(db).list_for_owner(user.id)
    farm_by_id = {f.id: f for f in farms}
    zones = ZoneRepository(db).list_for_owner(user.id)
    devices = DeviceRepository(db).list_for_owner(user.id)
    device_by_zone: Dict[uuid.UUID, Device] = {}
    for d in devices:
        if d.zone_id and (d.zone_id not in device_by_zone or d.status == "online"):
            device_by_zone[d.zone_id] = d
    sensors, irrigation, predictions = SensorRepository(db), IrrigationRepository(db), PredictionRepository(db)

    zone_cards, water_today, any_simulated = [], 0.0, False
    for zone in zones:
        field = db.get(Field, zone.field_id)
        farm = farm_by_id.get(field.farm_id)
        device = device_by_zone.get(zone.id)
        reading = sensors.latest_for_zone(zone.id)
        litres_today = irrigation.litres_since(zone.id, local_day_start(farm, now))
        water_today += litres_today
        prediction = predictions.latest_for_zone(zone.id)
        if prediction and now - prediction.created_at > timedelta(hours=24):
            prediction = None
        active = irrigation.active_for_zone(zone.id)
        simulated = bool((reading and reading.is_simulated) or (device and device.is_simulated))
        any_simulated = any_simulated or simulated
        zone_cards.append({
            "zone_id": zone.id, "zone_name": zone.name, "field_name": field.name,
            "farm_id": farm.id, "farm_name": farm.name, "irrigation_mode": zone.irrigation_mode,
            "crop": zone.crop_record.crop.name if zone.crop_record else None,
            "device_id": device.id if device else None, "device_name": device.name if device else None,
            "device_status": device.status if device else "unassigned",
            "estop_active": bool(device.estop_active) if device else False,
            "pump_on": bool(device.pump_on) if device else False,
            "reading_at": reading.recorded_at if reading else None,
            "reading_age_s": (now - reading.recorded_at).total_seconds() if reading else None,
            "soil_moisture_pct": reading.soil_moisture_pct if reading else None,
            "temperature_c": reading.temperature_c if reading else None,
            "humidity_pct": reading.humidity_pct if reading else None,
            "light_lux": reading.light_lux if reading else None,
            "rain_detected": reading.rain_detected if reading else None,
            "tank_level_pct": reading.tank_level_pct if reading else None,
            "flow_lpm": reading.flow_lpm if reading else None,
            "moisture_min_pct": zone.moisture_min_pct, "moisture_target_pct": zone.moisture_target_pct,
            "litres_today": round(litres_today, 1), "max_daily_litres": zone.max_daily_litres,
            "active_event_id": active.id if active else None,
            "is_simulated": simulated,
            "recommendation": None if prediction is None else {
                "prediction_id": prediction.id, "created_at": prediction.created_at,
                "irrigation_required": prediction.irrigation_required,
                "water_litres": prediction.water_litres, "confidence": prediction.confidence,
                "source": (prediction.data_quality or {}).get("source"),
                "window_start": prediction.window_start,
                "decision": (prediction.data_quality or {}).get("decision"),
            },
        })

    week_start = now - timedelta(days=7)
    zone_ids = [z.id for z in zones]
    week_events = irrigation.events(zone_ids, start=week_start, limit=2000)
    water_week = sum(e.actual_litres or 0.0 for e in week_events)

    weather_cards = []
    weather_repo = WeatherRepository(db)
    for farm in farms:
        record = weather_repo.latest_for_farm(farm.id)
        if record is None:
            weather_cards.append({"farm_id": farm.id, "farm_name": farm.name, "available": False,
                                  "has_location": farm.latitude is not None})
            continue
        weather_cards.append({
            "farm_id": farm.id, "farm_name": farm.name, "available": True, "has_location": True,
            "fetched_at": record.fetched_at, "stale": now - record.fetched_at > timedelta(hours=3),
            "temperature_c": record.temperature_c, "humidity_pct": record.humidity_pct,
            "wind_speed_ms": record.wind_speed_ms, "precipitation_mm": record.precipitation_mm,
            "description": weather_service.describe_weather_code(record.weather_code),
            "rain_probability_24h_pct": record.rain_probability_24h_pct,
            "rain_forecast_24h_mm": record.rain_forecast_24h_mm, "source": record.source,
        })

    analyses = AnalysisRepository(db).list_for_owner(user.id, limit=100)
    recent = [a for a in analyses if a.status == "completed" and now - a.created_at <= timedelta(days=30)]
    health_counts: Dict[str, int] = defaultdict(int)
    latest_by_field: Dict[uuid.UUID, AIAnalysis] = {}
    for a in recent:
        if a.image.field_id not in latest_by_field:
            latest_by_field[a.image.field_id] = a
    for a in latest_by_field.values():
        health_counts[a.overall_health] += 1

    return {
        "generated_at": now,
        "counts": FarmRepository(db).counts(user.id),
        "zones": zone_cards,
        "water": {"litres_today": round(water_today, 1), "litres_7d": round(water_week, 1),
                  "events_7d": len([e for e in week_events if e.status in ("completed", "aborted")])},
        "weather": weather_cards,
        "crop_health": {
            "fields_assessed_30d": len(latest_by_field), "by_level": dict(health_counts),
            "latest": [{"analysis_id": a.id, "field_id": a.image.field_id, "created_at": a.created_at,
                        "overall_health": a.overall_health} for a in list(latest_by_field.values())[:6]],
        },
        "unread_notifications": NotificationRepository(db).unread_count(user.id),
        "contains_simulated_data": any_simulated,
    }


# ---------------------------------------------------------------------- sensor trends
def _bucket_start(ts: datetime, bucket: str, tz: ZoneInfo) -> datetime:
    local = ts.astimezone(tz)
    if bucket == "day":
        return local.replace(hour=0, minute=0, second=0, microsecond=0)
    if bucket == "hour":
        return local.replace(minute=0, second=0, microsecond=0)
    minute = local.minute - local.minute % 5
    return local.replace(minute=minute, second=0, microsecond=0)


def choose_bucket(start: datetime, end: datetime, requested: str = "auto") -> str:
    if requested in ("raw", "5min", "hour", "day"):
        return requested
    span = end - start
    if span <= timedelta(hours=3):
        return "raw"
    if span <= timedelta(hours=36):
        return "5min"
    if span <= timedelta(days=21):
        return "hour"
    return "day"


def sensor_series(db: Session, device_ids: Sequence[uuid.UUID], start: datetime, end: datetime,
                  bucket: str, tz: ZoneInfo, limit: int = 20000) -> dict:
    rows = SensorRepository(db).history(device_ids=device_ids, start=start, end=end, limit=limit)
    simulated = any(r.is_simulated for r in rows)
    if bucket == "raw":
        points = [{"t": r.recorded_at, **{f: getattr(r, f) for f in SENSOR_FIELDS},
                   "rain_detected": r.rain_detected, "pump_on": r.pump_on} for r in rows[-2000:]]
        return {"bucket": "raw", "points": points, "contains_simulated_data": simulated, "rows": len(rows)}
    groups: Dict[datetime, List[SensorReading]] = defaultdict(list)
    for r in rows:
        groups[_bucket_start(r.recorded_at, bucket, tz)].append(r)
    points = []
    for key in sorted(groups):
        members = groups[key]
        point: dict = {"t": key, "samples": len(members)}
        for f in SENSOR_FIELDS:
            values = [getattr(m, f) for m in members if getattr(m, f) is not None]
            point[f] = round(sum(values) / len(values), 2) if values else None
        point["rain_detected"] = any(m.rain_detected for m in members)
        point["pump_on"] = any(m.pump_on for m in members)
        points.append(point)
    return {"bucket": bucket, "points": points, "contains_simulated_data": simulated, "rows": len(rows)}


# ---------------------------------------------------------------------- water & irrigation
def _period_key(d: date, group_by: str) -> str:
    if group_by == "week":
        iso = d.isocalendar()
        return f"{iso.year}-W{iso.week:02d}"
    if group_by == "month":
        return f"{d.year}-{d.month:02d}"
    return d.isoformat()


def water_usage(db: Session, zone_ids: Sequence[uuid.UUID], start: datetime, end: datetime,
                group_by: str, tz: ZoneInfo) -> dict:
    events = IrrigationRepository(db).events(zone_ids, start=start, end=end, limit=20000)
    buckets: Dict[str, dict] = {}
    if group_by == "day":  # dense axis: days without irrigation are real zeros
        day = start.astimezone(tz).date()
        last = end.astimezone(tz).date()
        while day <= last:
            buckets[day.isoformat()] = {"period": day.isoformat(), "litres": 0.0, "events": 0,
                                        "runtime_s": 0, "predicted_litres": 0.0}
            day += timedelta(days=1)
    by_trigger: Dict[str, float] = defaultdict(float)
    simulated = False
    for e in events:
        if e.status not in ("completed", "aborted"):
            continue
        key = _period_key((e.started_at or e.requested_at).astimezone(tz).date(), group_by)
        b = buckets.setdefault(key, {"period": key, "litres": 0.0, "events": 0, "runtime_s": 0,
                                     "predicted_litres": 0.0})
        b["litres"] += e.actual_litres or 0.0
        b["events"] += 1
        b["runtime_s"] += e.actual_duration_s or 0
        b["predicted_litres"] += e.planned_litres or 0.0
        by_trigger[e.trigger] += e.actual_litres or 0.0
        simulated = simulated or e.is_simulated
    periods = [buckets[k] for k in sorted(buckets)]
    for b in periods:
        b["litres"] = round(b["litres"], 1)
        b["predicted_litres"] = round(b["predicted_litres"], 1)
    total_events = sum(b["events"] for b in periods)
    return {
        "group_by": group_by, "periods": periods,
        "total_litres": round(sum(b["litres"] for b in periods), 1), "total_events": total_events,
        "total_runtime_s": sum(b["runtime_s"] for b in periods),
        "by_trigger": {k: round(v, 1) for k, v in by_trigger.items()},
        "contains_simulated_data": simulated,
    }


def predicted_vs_actual(db: Session, zone_ids: Sequence[uuid.UUID], start: datetime, end: datetime) -> dict:
    """Per irrigation event: what the model asked for, what was approved, what was delivered."""
    events = IrrigationRepository(db).events(zone_ids, start=start, end=end, limit=5000)
    rows = []
    for e in reversed(events):
        if e.status not in ("completed", "aborted") or e.prediction_id is None:
            continue
        prediction = db.get(MLPrediction, e.prediction_id)
        if prediction is None:
            continue
        rows.append({
            "event_id": e.id, "zone_id": e.zone_id, "at": e.started_at or e.requested_at,
            "predicted_litres": prediction.water_litres, "approved_litres": e.planned_litres,
            "actual_litres": e.actual_litres, "status": e.status, "stop_reason": e.stop_reason,
            "model_version": prediction.model_version, "is_simulated": e.is_simulated,
        })
    note = None
    if not rows:
        note = "No AI-triggered irrigation events in this period yet."
    return {"events": rows, "note": note,
            "definition": "predicted = ML requirement; approved = amount after safety limits; "
                          "actual = volume measured by the flow sensor."}


def water_savings(db: Session, zone: Zone, start: datetime, end: datetime, tz: ZoneInfo) -> dict:
    """Savings vs. the user's conventional baseline. Only reported when a valid baseline exists."""
    if zone.baseline_daily_litres is None:
        return {"available": False, "zone_id": zone.id,
                "reason": "No comparison baseline is set for this zone. Enter the average litres per day "
                          "used with your previous irrigation practice in the zone settings."}
    days = (end.astimezone(tz).date() - start.astimezone(tz).date()).days
    if days < MIN_DAYS_FOR_SAVINGS:
        return {"available": False, "zone_id": zone.id,
                "reason": f"At least {MIN_DAYS_FOR_SAVINGS} days are needed for a meaningful comparison."}
    events = [e for e in IrrigationRepository(db).events([zone.id], start=start, end=end, limit=20000)
              if e.status in ("completed", "aborted")]
    if not events:
        return {"available": False, "zone_id": zone.id, "reason": "No irrigation was recorded in this period."}
    if any(e.is_simulated for e in events):
        return {"available": False, "zone_id": zone.id,
                "reason": "This period contains simulated irrigation data, so no real saving can be stated."}
    actual = sum(e.actual_litres or 0.0 for e in events)
    baseline = zone.baseline_daily_litres * days
    saved = baseline - actual
    return {
        "available": True, "zone_id": zone.id, "days": days, "baseline_litres": round(baseline, 1),
        "actual_litres": round(actual, 1), "saved_litres": round(saved, 1),
        "saved_pct": round(saved / baseline * 100.0, 1) if baseline > 0 else None,
        "baseline_definition": f"{zone.baseline_daily_litres:.0f} L/day entered by the user as the "
                               "previous (conventional) practice for this zone.",
    }


def crop_health_history(db: Session, user: User, farm_id: Optional[uuid.UUID], start: datetime,
                        end: datetime) -> List[dict]:
    stmt = (select(AIAnalysis).join(CropImage)
            .where(AIAnalysis.owner_id == user.id, AIAnalysis.status == "completed",
                   AIAnalysis.created_at >= start, AIAnalysis.created_at <= end)
            .order_by(AIAnalysis.created_at))
    if farm_id:
        stmt = stmt.where(CropImage.farm_id == farm_id)
    out = []
    for a in db.scalars(stmt):
        metrics = (a.health_report or {}).get("metrics") or {}
        out.append({"analysis_id": a.id, "at": a.created_at, "field_id": a.image.field_id,
                    "overall_health": a.overall_health, "yellow_pct": metrics.get("yellow_pct"),
                    "brown_pct": metrics.get("brown_pct"),
                    "observations": len((a.health_report or {}).get("observations") or [])})
    return out


def summary(db: Session, user: User, farm_id: Optional[uuid.UUID], zone_id: Optional[uuid.UUID],
            start: datetime, end: datetime, group_by: str = "day") -> dict:
    """Everything the analytics page needs in one call."""
    tz = user_tz(user)
    zones = resolve_zones(db, user, farm_id, zone_id)
    zone_ids = [z.id for z in zones]
    devices = DeviceRepository(db).list_for_owner(user.id, zone_ids=zone_ids)
    bucket = "day" if end - start > timedelta(days=21) else "hour"
    usage = water_usage(db, zone_ids, start, end, group_by, tz)
    days = max(1, (end.astimezone(tz).date() - start.astimezone(tz).date()).days + 1)
    return {
        "range": {"start": start, "end": end, "timezone": str(tz), "days": days},
        "zones": [{"id": z.id, "name": z.name} for z in zones],
        "water_usage": usage,
        "irrigation_frequency": {"events": usage["total_events"],
                                 "events_per_week": round(usage["total_events"] / days * 7.0, 2)},
        "pump_runtime_s": usage["total_runtime_s"],
        "sensor_trends": sensor_series(db, [d.id for d in devices], start, end, bucket, tz),
        "predicted_vs_actual": predicted_vs_actual(db, zone_ids, start, end),
        "water_savings": [water_savings(db, z, start, end, tz) for z in zones],
        "crop_health": crop_health_history(db, user, farm_id, start, end),
    }
