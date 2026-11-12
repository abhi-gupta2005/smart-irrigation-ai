"""Device message ingestion: telemetry, status, command acknowledgements and alerts.

Called by ``app.mqtt.handlers.dispatch_message`` with an already validated payload and an
open transaction. Unknown devices are rejected – only registered devices are stored.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.models import Device, DeviceCommand, IrrigationEvent, SensorReading, UserSettings, Zone, utcnow
from app.models.enums import COMMAND_FINAL_STATUSES
from app.mqtt.payloads import AckPayload, AlertPayload, StatusPayload, TelemetryPayload
from app.repositories.device_repository import DeviceRepository, SensorRepository
from app.repositories.operations_repository import IrrigationRepository
from app.services import command_service
from app.services.notification_service import notify

log = logging.getLogger(__name__)

MIN_VALID_EPOCH = 1_700_000_000  # 2023-11-14: anything earlier means "clock not synced"
NO_FLOW_LPM = 0.3
LEAK_FLOW_LPM = 0.5

# Stop reasons reported by the firmware that mean the run was cut short by a protection.
SAFETY_STOP_REASONS = {
    "tank_low", "dry_run", "no_flow", "estop", "rain", "sensor_fault", "flow_fault", "leak",
}

ALERT_CODE_MAP = {
    "DRY_RUN": ("pump_malfunction", "Pump dry-run protection tripped"),
    "NO_FLOW": ("pump_malfunction", "Pump running without water flow"),
    "TANK_LOW": ("tank_empty", "Water tank level is low"),
    "TANK_EMPTY": ("tank_empty", "Water tank is empty"),
    "LEAK": ("abnormal_flow", "Water flow detected while the pump is off"),
    "FLOW_ABNORMAL": ("abnormal_flow", "Abnormal water flow"),
    "SENSOR_FAULT": ("sensor_failure", "Sensor fault reported by the device"),
    "ESTOP": ("emergency_stop", "Emergency stop activated"),
    "RAIN_STOP": ("irrigation_blocked", "Irrigation stopped because rain was detected"),
    "MAX_DURATION": ("system", "Irrigation stopped at the maximum duration limit"),
    "MAX_VOLUME": ("system", "Irrigation stopped at the maximum volume limit"),
    "OFFLINE_MODE": ("system", "Device operated in offline fail-safe mode"),
    "LOCAL_IRRIGATION_START": ("irrigation_started", "Offline fail-safe irrigation started"),
    "LOCAL_IRRIGATION_END": ("irrigation_completed", "Offline fail-safe irrigation finished"),
}


def _device_time(ts: Optional[int], now: datetime) -> datetime:
    """Use the device timestamp when its clock is plausible, otherwise the receive time."""
    if ts and ts >= MIN_VALID_EPOCH:
        candidate = datetime.fromtimestamp(ts, tz=timezone.utc)
        if candidate <= now + timedelta(minutes=5):
            return candidate
    return now


def _get_device(db: Session, device_uid: str) -> Optional[Device]:
    device = DeviceRepository(db).get_by_uid(device_uid)
    if device is None:
        log.warning("Message from unregistered device %s ignored", device_uid)
    return device


def _zone_label(db: Session, device: Device) -> tuple[Optional[Zone], str]:
    zone = db.get(Zone, device.zone_id) if device.zone_id else None
    return zone, (f"zone '{zone.name}'" if zone else f"device '{device.name}'")


# ---------------------------------------------------------------------- telemetry
def handle_telemetry(db: Session, device_uid: str, p: TelemetryPayload) -> bool:
    device = _get_device(db, device_uid)
    if device is None:
        return False
    now = utcnow()
    recorded_at = _device_time(p.ts, now)

    duplicate = db.scalar(
        select(SensorReading.id).where(
            SensorReading.device_id == device.id, SensorReading.recorded_at == recorded_at,
            SensorReading.seq == p.seq,
        )
    )
    if duplicate is not None:  # QoS 1 redelivery or replay of an already stored buffer entry
        return True

    simulated = bool(p.sim or device.is_simulated)
    previous = SensorRepository(db).latest_for_device(device.id)
    reading = SensorReading(
        device_id=device.id, zone_id=device.zone_id, recorded_at=recorded_at, received_at=now, seq=p.seq,
        soil_moisture_pct=p.soil_moisture, temperature_c=p.temperature, humidity_pct=p.humidity,
        light_lux=p.light, rain_detected=p.rain, rain_level_pct=p.rain_level, flow_lpm=p.flow_lpm,
        total_litres=p.total_litres, tank_level_pct=p.tank_level, pump_on=p.pump, valve_open=p.valve,
        is_buffered=p.buffered, is_simulated=simulated,
    )
    db.add(reading)

    was_online = device.status == "online"
    device.last_seen_at = now
    device.status = "online"
    if not p.buffered and p.pump is not None:
        device.pump_on = p.pump
    db.flush()

    if not was_online:
        _on_device_online(db, device)
    if not p.buffered:
        _evaluate_reading_alerts(db, device, reading, previous, p.invalid_fields)
    return True


def _evaluate_reading_alerts(db: Session, device: Device, reading: SensorReading,
                             previous: Optional[SensorReading], invalid_fields: list[str]) -> None:
    zone, label = _zone_label(db, device)
    common = dict(user_id=device.owner_id, zone_id=device.zone_id, device_id=device.id)

    if zone is not None and reading.soil_moisture_pct is not None \
            and reading.soil_moisture_pct < zone.moisture_min_pct:
        notify(db, type="low_soil_moisture", severity="warning",
               title=f"Low soil moisture in {label}",
               message=f"Soil moisture is {reading.soil_moisture_pct:.1f} %, below the threshold of "
                       f"{zone.moisture_min_pct:.0f} %.",
               data={"soil_moisture_pct": reading.soil_moisture_pct}, cooldown_minutes=60, **common)

    if zone is not None and reading.tank_level_pct is not None \
            and reading.tank_level_pct < zone.min_tank_level_pct:
        notify(db, type="tank_empty", severity="critical", title=f"Water tank low for {label}",
               message=f"Tank level is {reading.tank_level_pct:.0f} %, below the minimum of "
                       f"{zone.min_tank_level_pct:.0f} %. Irrigation is blocked until it is refilled.",
               data={"tank_level_pct": reading.tank_level_pct}, cooldown_minutes=60, **common)

    if reading.temperature_c is not None:
        settings = db.scalar(select(UserSettings).where(UserSettings.user_id == device.owner_id))
        limit = settings.high_temperature_c if settings else 40.0
        if reading.temperature_c > limit:
            notify(db, type="high_temperature", severity="warning", title=f"High temperature at {label}",
                   message=f"Air temperature is {reading.temperature_c:.1f} °C (limit {limit:.0f} °C).",
                   data={"temperature_c": reading.temperature_c}, cooldown_minutes=180, **common)

    # Flow plausibility needs two consecutive readings so a single noisy sample is ignored.
    if previous is not None and reading.flow_lpm is not None and previous.flow_lpm is not None:
        if reading.pump_on and previous.pump_on and reading.flow_lpm < NO_FLOW_LPM \
                and previous.flow_lpm < NO_FLOW_LPM:
            notify(db, type="pump_malfunction", severity="critical",
                   title=f"Pump running without flow at {label}",
                   message="The pump is on but the flow sensor measures no water. Check the tank, "
                           "suction line, pump and flow sensor.",
                   cooldown_minutes=30, **common)
        if reading.pump_on is False and previous.pump_on is False and reading.flow_lpm > LEAK_FLOW_LPM \
                and previous.flow_lpm > LEAK_FLOW_LPM:
            notify(db, type="abnormal_flow", severity="warning",
                   title=f"Water flowing while the pump is off at {label}",
                   message=f"{reading.flow_lpm:.1f} L/min measured with the pump off. Possible leak or "
                           "a valve stuck open.",
                   cooldown_minutes=60, **common)

    if invalid_fields:
        notify(db, type="sensor_failure", severity="warning", title=f"Implausible sensor values from {label}",
               message="Out-of-range values were discarded for: " + ", ".join(sorted(invalid_fields)) + ".",
               data={"fields": invalid_fields}, cooldown_minutes=120, **common)


# ---------------------------------------------------------------------- status
def _on_device_online(db: Session, device: Device) -> None:
    notify(db, user_id=device.owner_id, type="device_online", severity="info", device_id=device.id,
           zone_id=device.zone_id, title=f"Device '{device.name}' is online", cooldown_minutes=10)
    try:
        command_service.sync_device_config(db, device)
    except Exception:  # config sync is best-effort; never block ingestion
        log.exception("Config sync failed for %s", device.device_uid)


def mark_device_offline(db: Session, device: Device, reason: str) -> None:
    if device.status == "offline":
        return
    device.status = "offline"
    device.pump_on = False
    notify(db, user_id=device.owner_id, type="device_offline", severity="critical", device_id=device.id,
           zone_id=device.zone_id, title=f"Device '{device.name}' is offline",
           message=f"{reason} The controller keeps its local safety rules while disconnected.",
           cooldown_minutes=10)


def handle_status(db: Session, device_uid: str, p: StatusPayload) -> bool:
    device = _get_device(db, device_uid)
    if device is None:
        return False
    now = utcnow()
    if p.fw:
        device.firmware_version = p.fw
    if p.ip:
        device.ip_address = p.ip
    if p.rssi is not None:
        device.rssi = p.rssi
    if p.uptime_s is not None:
        device.uptime_s = p.uptime_s
    if p.mode:
        device.operating_mode = p.mode
    if p.sim:
        device.is_simulated = True

    if p.state == "offline":
        mark_device_offline(db, device, "The broker reported the connection as lost (last will).")
        return True

    was_online = device.status == "online"
    device.status = "online"
    device.last_seen_at = now
    if p.pump is not None:
        device.pump_on = p.pump

    if p.sensors:
        old_faults = {k for k, v in (device.sensor_health or {}).items() if v != "ok"}
        new_faults = {k for k, v in p.sensors.items() if v != "ok"}
        device.sensor_health = dict(p.sensors)
        if new_faults - old_faults:
            notify(db, user_id=device.owner_id, type="sensor_failure", severity="warning",
                   device_id=device.id, zone_id=device.zone_id,
                   title=f"Sensor fault on '{device.name}'",
                   message="Faulty sensors: " + ", ".join(sorted(new_faults)) + ".",
                   data={"sensors": sorted(new_faults)}, cooldown_minutes=120)

    if p.estop is not None:
        if p.estop and not device.estop_active:
            notify(db, user_id=device.owner_id, type="emergency_stop", severity="critical",
                   device_id=device.id, zone_id=device.zone_id,
                   title=f"Emergency stop active on '{device.name}'",
                   message="Pump and valves are locked off until the emergency stop is cleared.")
        device.estop_active = p.estop
    db.flush()
    if not was_online:
        _on_device_online(db, device)
    return True


# ---------------------------------------------------------------------- acknowledgements
def handle_ack(db: Session, device_uid: str, p: AckPayload) -> bool:
    device = _get_device(db, device_uid)
    if device is None:
        return False
    command = db.get(DeviceCommand, p.command_id)
    if command is None or command.device_id != device.id:
        log.warning("Ack for unknown command %s from %s", p.command_id, device_uid)
        return False
    now = utcnow()
    device.last_seen_at = now
    if command.status in COMMAND_FINAL_STATUSES and command.status != "expired":
        return True  # duplicate / late acknowledgement

    event = IrrigationRepository(db).by_command(command.id)
    zone, label = _zone_label(db, device)
    common = dict(user_id=device.owner_id, zone_id=command.zone_id, device_id=device.id)

    if p.status == "accepted":
        command.status = "accepted"
        command.acked_at = now
        if command.command_type == "pump_on":
            device.pump_on = True
            if event is not None and event.status == "requested":
                event.status = "running"
                event.started_at = now
                notify(db, type="irrigation_started", severity="info", title=f"Irrigation started in {label}",
                       message=f"Planned: {event.planned_duration_s or 0} s, up to "
                               f"{event.planned_litres or 0:.0f} L ({event.trigger.replace('_', ' ')}).",
                       data={"event_id": str(event.id)}, **common)
        return True

    command.acked_at = command.acked_at or now
    command.completed_at = now
    command.reason = p.reason
    command.result = {k: v for k, v in {"litres": p.litres, "duration_s": p.duration_s,
                                        "reason": p.reason}.items() if v is not None}

    if p.status == "completed":
        command.status = "completed"
        if command.command_type == "pump_on":
            device.pump_on = False
            if event is not None and event.status in ("requested", "running"):
                _finish_event(event, now, p.litres, p.duration_s, p.reason)
                safety = event.status == "aborted"
                notify(db, type="irrigation_completed", severity="warning" if safety else "info",
                       title=f"Irrigation {'stopped early' if safety else 'completed'} in {label}",
                       message=f"{event.actual_litres or 0:.1f} L in {event.actual_duration_s or 0} s"
                               + (f" (stopped: {p.reason})" if p.reason else "") + ".",
                       data={"event_id": str(event.id), "stop_reason": p.reason}, **common)
        elif command.command_type == "pump_off":
            device.pump_on = False
        elif command.command_type == "emergency_stop":
            device.pump_on = False
            device.estop_active = True
        elif command.command_type == "clear_emergency_stop":
            device.estop_active = False
        return True

    # rejected / failed
    command.status = p.status
    if event is not None and event.status in ("requested", "running"):
        event.status = "rejected" if p.status == "rejected" else "failed"
        event.ended_at = now
        event.stop_reason = (p.reason or p.status)[:60]
    if command.command_type == "pump_on":
        notify(db, type="irrigation_blocked", severity="warning",
               title=f"Device refused irrigation in {label}",
               message=f"The controller's local safety rules {p.status} the command"
                       + (f": {p.reason}" if p.reason else "") + ".",
               data={"command_id": str(command.id), "reason": p.reason}, **common)
    return True


def _finish_event(event: IrrigationEvent, now: datetime, litres: Optional[float],
                  duration_s: Optional[int], reason: Optional[str]) -> None:
    event.ended_at = now
    event.actual_litres = litres if litres is not None else 0.0
    if duration_s is not None:
        event.actual_duration_s = duration_s
    elif event.started_at is not None:
        event.actual_duration_s = int((now - event.started_at).total_seconds())
    if event.started_at is None:
        event.started_at = now - timedelta(seconds=event.actual_duration_s or 0)
    event.stop_reason = (reason or "completed")[:60]
    event.status = "aborted" if (reason or "") in SAFETY_STOP_REASONS else "completed"


# ---------------------------------------------------------------------- alerts
def handle_alerts(db: Session, device_uid: str, p: AlertPayload) -> bool:
    device = _get_device(db, device_uid)
    if device is None:
        return False
    now = utcnow()
    device.last_seen_at = now
    code = p.code.upper()
    type_, default_title = ALERT_CODE_MAP.get(code, ("system", f"Device alert {code}"))
    zone, label = _zone_label(db, device)

    if code == "ESTOP":
        device.estop_active = True
        device.pump_on = False
    if code == "LOCAL_IRRIGATION_START" and device.zone_id:
        db.add(IrrigationEvent(zone_id=device.zone_id, device_id=device.id, trigger="local_failsafe",
                               status="running", requested_at=now, started_at=now,
                               is_simulated=device.is_simulated,
                               decision={"source": "device", "note": "offline fail-safe rule"}))
    if code == "LOCAL_IRRIGATION_END" and device.zone_id:
        event = db.scalar(
            select(IrrigationEvent).where(
                IrrigationEvent.zone_id == device.zone_id, IrrigationEvent.trigger == "local_failsafe",
                IrrigationEvent.status == "running",
            ).order_by(IrrigationEvent.requested_at.desc())
        )
        if event is None:
            duration = p.duration_s or 0
            event = IrrigationEvent(zone_id=device.zone_id, device_id=device.id, trigger="local_failsafe",
                                    status="running", requested_at=now - timedelta(seconds=duration),
                                    started_at=now - timedelta(seconds=duration),
                                    is_simulated=device.is_simulated,
                                    decision={"source": "device", "note": "offline fail-safe rule"})
            db.add(event)
        _finish_event(event, now, p.litres, p.duration_s, None)

    cooldown = 0 if code.startswith("LOCAL_IRRIGATION") or code == "ESTOP" else 15
    notify(db, user_id=device.owner_id, type=type_, severity=p.severity, device_id=device.id,
           zone_id=device.zone_id, title=f"{default_title} ({label})",
           message=p.message or default_title,
           data={"code": code, "value": p.value, "litres": p.litres, "duration_s": p.duration_s},
           cooldown_minutes=cooldown)
    return True


# ---------------------------------------------------------------------- housekeeping (workers)
def detect_offline_devices(db: Session) -> int:
    """Mark devices offline when nothing has been received for DEVICE_OFFLINE_AFTER_S."""
    cutoff = utcnow() - timedelta(seconds=get_settings().device_offline_after_s)
    stale = db.scalars(
        select(Device).where(Device.status == "online",
                             (Device.last_seen_at.is_(None)) | (Device.last_seen_at < cutoff))
    )
    count = 0
    for device in stale:
        mark_device_offline(db, device, "No message received within the heartbeat window.")
        count += 1
    return count


def expire_commands(db: Session) -> int:
    """Expire unacknowledged commands and close irrigation events that never reported back."""
    now = utcnow()
    count = 0
    for command in db.scalars(
        select(DeviceCommand).where(DeviceCommand.status.in_(("pending", "sent")),
                                    DeviceCommand.expires_at < now)
    ):
        command.status = "expired"
        command.completed_at = now
        command.reason = "no_acknowledgement"
        event = IrrigationRepository(db).by_command(command.id)
        if event is not None and event.status == "requested":
            event.status = "failed"
            event.ended_at = now
            event.stop_reason = "no_acknowledgement"
        if command.command_type == "pump_on":
            device = db.get(Device, command.device_id)
            if device is not None:
                notify(db, user_id=device.owner_id, type="irrigation_blocked", severity="warning",
                       device_id=device.id, zone_id=command.zone_id,
                       title=f"No response from '{device.name}'",
                       message="The irrigation command was not acknowledged before it expired, "
                               "so it was cancelled.", cooldown_minutes=5)
        count += 1

    # Accepted pump_on commands whose completion report never arrived (device reset / lost link).
    for command in db.scalars(
        select(DeviceCommand).where(DeviceCommand.status == "accepted",
                                    DeviceCommand.command_type == "pump_on")
    ):
        planned = int((command.payload or {}).get("duration_s") or 0)
        deadline = (command.acked_at or command.issued_at) + timedelta(seconds=planned + 180)
        if now > deadline:
            command.status = "failed"
            command.completed_at = now
            command.reason = "no_completion_report"
            event = IrrigationRepository(db).by_command(command.id)
            if event is not None and event.status == "running":
                event.status = "failed"
                event.ended_at = now
                event.stop_reason = "no_completion_report"
            count += 1
    return count
