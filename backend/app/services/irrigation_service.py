"""Irrigation orchestration: gather state -> decision engine -> command to the ESP32.

Three operating modes per zone:
* manual    – the user starts / stops irrigation from the dashboard
* scheduled – user-defined weekly schedules (worker: run_due_schedules)
* ai_auto   – ML prediction + decision engine every AI_AUTO_INTERVAL_S (worker: run_ai_cycle)

Every path goes through ``decision_engine.decide`` – there is no way to send a pump
command that skips the safety validation. Stopping and emergency stop are always allowed.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, time, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.models import (
    Device, DeviceCommand, Farm, Field, IrrigationEvent, IrrigationSchedule, MLPrediction, Zone, utcnow,
)
from app.mqtt.bus import get_bus
from app.repositories.device_repository import DeviceRepository, SensorRepository
from app.repositories.farm_repository import ZoneRepository
from app.repositories.operations_repository import (
    IrrigationRepository, ScheduleRepository, WeatherRepository,
)
from app.services import command_service, prediction_service
from app.services.decision_engine import (
    Decision, DeviceState, IrrigationRequest, PredictionSummary, SensorSnapshot, UsageState,
    WeatherOutlook, ZoneLimits, decide,
)
from app.services.errors import SafetyBlockedError, ServiceError, UnavailableError
from app.services.notification_service import notify

log = logging.getLogger(__name__)

WEATHER_MAX_AGE = timedelta(hours=6)
ESTOP_TTL_S = 600


# ---------------------------------------------------------------------- state gathering
def zone_limits(zone: Zone) -> ZoneLimits:
    return ZoneLimits(
        moisture_min_pct=zone.moisture_min_pct, moisture_target_pct=zone.moisture_target_pct,
        max_duration_s=zone.max_duration_s, max_litres_per_event=zone.max_litres_per_event,
        max_daily_litres=zone.max_daily_litres, min_tank_level_pct=zone.min_tank_level_pct,
        min_interval_minutes=zone.min_interval_minutes,
        rain_defer_probability_pct=zone.rain_defer_probability_pct, rain_defer_mm=zone.rain_defer_mm,
        flow_rate_lpm=zone.flow_rate_lpm,
    )


def device_state(device: Optional[Device]) -> DeviceState:
    if device is None:
        return DeviceState(assigned=False)
    health = device.sensor_health or {}
    return DeviceState(
        assigned=True, online=device.status == "online", reachable=get_bus().can_reach(device.device_uid),
        estop_active=device.estop_active, pump_on=device.pump_on,
        soil_sensor_ok=health.get("soil", "ok") == "ok", tank_sensor_ok=health.get("tank", "ok") == "ok",
        flow_sensor_ok=health.get("flow", "ok") == "ok",
    )


def sensor_snapshot(db: Session, zone: Zone, now: datetime) -> SensorSnapshot:
    reading = SensorRepository(db).latest_for_zone(zone.id)
    if reading is None:
        return SensorSnapshot()
    return SensorSnapshot(
        soil_moisture_pct=reading.soil_moisture_pct, tank_level_pct=reading.tank_level_pct,
        rain_detected=reading.rain_detected, age_s=max(0.0, (now - reading.recorded_at).total_seconds()),
    )


def weather_outlook(db: Session, farm: Farm, now: datetime) -> WeatherOutlook:
    record = WeatherRepository(db).latest_for_farm(farm.id)
    if record is None or now - record.fetched_at > WEATHER_MAX_AGE:
        return WeatherOutlook(available=False)
    return WeatherOutlook(available=True, rain_probability_24h_pct=record.rain_probability_24h_pct,
                          rain_forecast_24h_mm=record.rain_forecast_24h_mm)


def local_day_start(farm: Farm, now: datetime) -> datetime:
    tz = prediction_service.farm_tz(farm)
    local = now.astimezone(tz)
    return datetime.combine(local.date(), time.min, tzinfo=tz).astimezone(timezone.utc)


def usage_state(db: Session, zone: Zone, farm: Farm, now: datetime) -> UsageState:
    repo = IrrigationRepository(db)
    last = repo.last_completed(zone.id)
    since = (now - last.ended_at).total_seconds() / 60.0 if last and last.ended_at else None
    return UsageState(
        litres_today=repo.litres_since(zone.id, local_day_start(farm, now)),
        minutes_since_last_irrigation=since,
        irrigation_active=repo.active_for_zone(zone.id) is not None,
    )


def prediction_summary(prediction: Optional[MLPrediction]) -> PredictionSummary:
    if prediction is None:
        return PredictionSummary(available=False)
    return PredictionSummary(
        available=True, irrigation_required=prediction.irrigation_required,
        water_litres=prediction.water_litres, confidence=prediction.confidence,
        model_version=f"{prediction.model_name} {prediction.model_version}",
        prediction_id=str(prediction.id),
    )


def evaluate(db: Session, zone: Zone, request: IrrigationRequest,
             prediction: Optional[MLPrediction] = None) -> tuple[Decision, Optional[Device]]:
    """Run the decision engine for a zone without executing anything."""
    now = utcnow()
    field = db.get(Field, zone.field_id)
    farm = db.get(Farm, field.farm_id)
    device = DeviceRepository(db).for_zone(zone.id)
    decision = decide(
        request, zone_limits(zone), device_state(device), sensor_snapshot(db, zone, now),
        weather_outlook(db, farm, now), prediction_summary(prediction), usage_state(db, zone, farm, now),
        sensor_stale_after_s=get_settings().sensor_stale_after_s,
    )
    return decision, device


# ---------------------------------------------------------------------- actions
def start_irrigation(db: Session, zone: Zone, request: IrrigationRequest, *,
                     user_id: Optional[uuid.UUID] = None, prediction: Optional[MLPrediction] = None,
                     raise_on_block: bool = True) -> dict:
    decision, device = evaluate(db, zone, request, prediction)
    if not decision.approved:
        if raise_on_block:
            raise SafetyBlockedError(decision.summary or "Irrigation was not approved",
                                     extra={"decision": decision.to_dict()})
        return {"decision": decision, "event": None, "command": None}

    event = IrrigationEvent(
        zone_id=zone.id, device_id=device.id, prediction_id=prediction.id if prediction else None,
        trigger=request.trigger, status="requested", planned_duration_s=decision.duration_s,
        planned_litres=decision.litres, decision=decision.to_dict(), is_simulated=device.is_simulated,
    )
    db.add(event)
    db.commit()
    command = command_service.issue_command(
        db, device, "pump_on", zone_id=zone.id,
        params={"duration_s": decision.duration_s, "max_litres": decision.litres_cap,
                "valve": zone.valve_index},
        issued_by={"manual": "user", "scheduled": "schedule", "ai_auto": "ai"}[request.trigger],
        user_id=user_id,
    )
    db.refresh(event)
    event.command_id = command.id
    if command.status == "failed" and event.status == "requested":
        event.status = "failed"
        event.ended_at = utcnow()
        event.stop_reason = command.reason
    db.commit()
    if command.status == "failed":
        if raise_on_block:
            raise UnavailableError("The command could not be delivered to the controller "
                                   "(no MQTT connection).", code="transport_unavailable")
    return {"decision": decision, "event": event, "command": command}


def _device_for_zone(db: Session, zone: Zone) -> Device:
    device = DeviceRepository(db).for_zone(zone.id)
    if device is None:
        raise ServiceError("No ESP32 controller is assigned to this zone.", code="no_device")
    return device


def stop_irrigation(db: Session, zone: Zone, user_id: Optional[uuid.UUID] = None) -> DeviceCommand:
    device = _device_for_zone(db, zone)
    command = command_service.issue_command(db, device, "pump_off", zone_id=zone.id,
                                            params={"valve": zone.valve_index}, user_id=user_id)
    if command.status == "failed":
        raise UnavailableError("The stop command could not be delivered. The controller will still stop "
                               "by itself at its duration / volume limit.", code="transport_unavailable")
    return command


def emergency_stop(db: Session, device: Device, user_id: Optional[uuid.UUID] = None) -> DeviceCommand:
    """Latch the emergency stop. The backend lock is set immediately, even if the device is offline."""
    device.estop_active = True
    db.commit()
    command = command_service.issue_command(db, device, "emergency_stop", user_id=user_id, ttl_s=ESTOP_TTL_S)
    notify(db, user_id=device.owner_id, type="emergency_stop", severity="critical", device_id=device.id,
           zone_id=device.zone_id, title=f"Emergency stop requested for '{device.name}'",
           message="Irrigation is locked for this controller until the emergency stop is cleared."
                   + ("" if command.status != "failed" else " The controller is currently unreachable; "
                      "the lock is enforced by the cloud and the command was not delivered."))
    db.commit()
    return command


def clear_emergency_stop(db: Session, device: Device, user_id: Optional[uuid.UUID] = None) -> Optional[DeviceCommand]:
    if get_bus().can_reach(device.device_uid) and device.status == "online":
        command = command_service.issue_command(db, device, "clear_emergency_stop", user_id=user_id)
        if command.status != "failed":
            return command  # the flag is cleared when the device acknowledges
    # Device unreachable: release the cloud lock; a latched device re-asserts it on reconnect.
    device.estop_active = False
    db.commit()
    return None


# ---------------------------------------------------------------------- automatic modes (workers)
def run_ai_cycle(db: Session, zone: Zone, owner_id: uuid.UUID, execute: bool = True) -> dict:
    """One AI-assisted cycle: predict -> decide -> (optionally) irrigate."""
    try:
        prediction = prediction_service.predict_for_zone(db, zone, owner_id, announce=True)
    except ServiceError as exc:
        log.info("AI cycle skipped for zone %s: %s", zone.id, exc.detail)
        return {"prediction": None, "decision": None, "event": None, "error": exc.detail}
    db.commit()
    request = IrrigationRequest(trigger="ai_auto")
    if execute:
        outcome = start_irrigation(db, zone, request, prediction=prediction, raise_on_block=False)
    else:
        decision, _ = evaluate(db, zone, request, prediction)
        outcome = {"decision": decision, "event": None, "command": None}
    decision: Decision = outcome["decision"]
    quality = dict(prediction.data_quality or {})
    quality["decision"] = {"action": decision.action, "summary": decision.summary, "executed": execute,
                           "at": utcnow().isoformat()}
    prediction.data_quality = quality
    if execute and decision.action == "blocked":
        notify(db, user_id=owner_id, type="irrigation_blocked", severity="warning", zone_id=zone.id,
               title=f"Automatic irrigation blocked in zone '{zone.name}'", message=decision.summary,
               data={"prediction_id": str(prediction.id)}, cooldown_minutes=60)
    elif execute and decision.action == "defer":
        notify(db, user_id=owner_id, type="irrigation_blocked", severity="info", zone_id=zone.id,
               title=f"Irrigation deferred in zone '{zone.name}'", message=decision.summary,
               cooldown_minutes=360)
    db.commit()
    return {"prediction": prediction, **outcome, "error": None}


def run_all_ai_zones(db: Session) -> int:
    count = 0
    for zone in ZoneRepository(db).list_by_mode("ai_auto"):
        field = db.get(Field, zone.field_id)
        farm = db.get(Farm, field.farm_id)
        try:
            run_ai_cycle(db, zone, farm.owner_id)
            count += 1
        except Exception:
            db.rollback()
            log.exception("AI cycle failed for zone %s", zone.id)
    return count


def schedule_is_due(schedule: IrrigationSchedule, farm: Farm, now: datetime, window_minutes: int = 5) -> bool:
    tz = prediction_service.farm_tz(farm)
    local = now.astimezone(tz)
    if local.weekday() not in (schedule.days_of_week or []):
        return False
    minute = local.hour * 60 + local.minute
    if not schedule.start_minute <= minute < schedule.start_minute + window_minutes:
        return False
    if schedule.last_run_at is not None and schedule.last_run_at.astimezone(tz).date() == local.date():
        return False
    return True


def run_due_schedules(db: Session, now: Optional[datetime] = None) -> int:
    now = now or utcnow()
    started = 0
    for schedule in ScheduleRepository(db).enabled():
        zone = db.get(Zone, schedule.zone_id)
        if zone is None or zone.irrigation_mode != "scheduled":
            continue
        field = db.get(Field, zone.field_id)
        farm = db.get(Farm, field.farm_id)
        if not schedule_is_due(schedule, farm, now):
            continue
        schedule.last_run_at = now  # one attempt per day, whatever the outcome
        db.commit()
        try:
            outcome = start_irrigation(
                db, zone, IrrigationRequest(trigger="scheduled", duration_s=schedule.duration_s),
                raise_on_block=False,
            )
        except Exception:
            db.rollback()
            log.exception("Scheduled irrigation failed for zone %s", zone.id)
            continue
        decision = outcome["decision"]
        if decision.approved:
            started += 1
        else:
            notify(db, user_id=farm.owner_id, type="irrigation_blocked",
                   severity="warning" if decision.action == "blocked" else "info", zone_id=zone.id,
                   title=f"Schedule '{schedule.name}' did not run in zone '{zone.name}'",
                   message=decision.summary)
            db.commit()
    return started
