"""/api/v1/devices – ESP32 registration, credentials, status and troubleshooting."""
from __future__ import annotations

import logging
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.presenters import device_out
from app.config.settings import get_settings
from app.db.session import get_db
from app.models import Device, Farm, Field, User, Zone, utcnow
from app.mqtt import topics
from app.mqtt.bus import get_bus
from app.repositories.device_repository import CommandRepository, DeviceRepository, SensorRepository
from app.repositories.farm_repository import ZoneRepository
from app.repositories.operations_repository import NotificationRepository
from app.schemas.device import (
    CommandOut, DeviceCreate, DeviceCredentials, DeviceDiagnostics, DeviceOut, DeviceUpdate,
    DiagnosticItem, MqttConnectionInfo,
)
from app.schemas.operations import NotificationOut
from app.security import device_auth
from app.security.deps import get_current_user
from app.services import command_service
from app.services.errors import ServiceError
from app.simulator.manager import get_simulator

log = logging.getLogger(__name__)
router = APIRouter(prefix="/devices", tags=["devices"])


def _sync_broker(device_uid: str, secret: Optional[str]) -> str:
    """Keep the Mosquitto password file in sync when MQTT_PASSWD_FILE is configured."""
    passwd_file = get_settings().mqtt_passwd_file
    if not passwd_file:
        return ("manual: add this device to the broker with "
                f"`python mqtt/scripts/manage_devices.py add {device_uid}` (see docs/MQTT.md)")
    try:
        device_auth.upsert_mosquitto_user(passwd_file, device_uid, secret)
        return "password file updated – reload the broker (SIGHUP) to apply"
    except OSError as exc:
        log.error("Could not update the Mosquitto password file: %s", exc)
        return f"failed to update the broker password file: {exc}"


def _credentials(db: Session, device: Device, secret: str, broker_sync: str) -> DeviceCredentials:
    settings = get_settings()
    zone = db.get(Zone, device.zone_id) if device.zone_id else None
    field = db.get(Field, zone.field_id) if zone else None
    farm = db.get(Farm, field.farm_id) if field else None
    return DeviceCredentials(
        device=device_out(db, device), device_secret=secret,
        mqtt=MqttConnectionInfo(
            host=settings.mqtt_host, port=settings.mqtt_port, tls=settings.mqtt_tls,
            username=device.device_uid, client_id=device.device_uid,
            topics={kind: topics.topic_for(device.device_uid, kind)
                    for kind in (topics.TELEMETRY, topics.STATUS, topics.COMMANDS, topics.ACK, topics.ALERTS)},
        ),
        broker_sync=broker_sync,
        firmware_config={
            "DEVICE_ID": device.device_uid, "DEVICE_SECRET": secret, "MQTT_HOST": settings.mqtt_host,
            "MQTT_PORT": str(settings.mqtt_port), "FARM_ID": str(farm.id) if farm else "",
            "ZONE_ID": str(zone.id) if zone else "",
        },
    )


@router.get("", response_model=List[DeviceOut])
def list_devices(farm_id: Optional[uuid.UUID] = Query(None), user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    zone_ids = None
    if farm_id:
        zone_ids = [z.id for z in ZoneRepository(db).list_for_owner(user.id, farm_id=farm_id)]
    return [device_out(db, d) for d in DeviceRepository(db).list_for_owner(user.id, zone_ids)]


@router.post("", response_model=DeviceCredentials, status_code=status.HTTP_201_CREATED)
def register_device(body: DeviceCreate, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    """Register a controller. The device secret is shown ONCE in this response."""
    settings = get_settings()
    if body.simulated and not settings.simulator_enabled:
        raise ServiceError("Simulated devices are only available when SIMULATOR_ENABLED=true (mock mode).",
                           code="simulator_disabled")
    if body.zone_id:
        ZoneRepository(db).get_owned(body.zone_id, user.id)
    secret = device_auth.generate_device_secret()
    device = Device(owner_id=user.id, zone_id=body.zone_id, name=body.name,
                    device_uid=device_auth.generate_device_uid(),
                    secret_hash=device_auth.hash_device_secret(secret), is_simulated=body.simulated)
    DeviceRepository(db).add(device)
    db.commit()
    if body.simulated:
        get_simulator().attach_from_db(device, db)
        broker_sync = "not needed (simulated device runs inside the backend)"
        db.refresh(device)
    else:
        broker_sync = _sync_broker(device.device_uid, secret)
    return _credentials(db, device, secret, broker_sync)


@router.get("/{device_id}", response_model=DeviceOut)
def get_device(device_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return device_out(db, DeviceRepository(db).get_owned(device_id, user.id))


@router.patch("/{device_id}", response_model=DeviceOut)
def update_device(device_id: uuid.UUID, body: DeviceUpdate, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    device = DeviceRepository(db).get_owned(device_id, user.id)
    if body.name is not None:
        device.name = body.name
    if body.unassign:
        device.zone_id = None
    elif body.zone_id is not None:
        ZoneRepository(db).get_owned(body.zone_id, user.id)
        device.zone_id = body.zone_id
    db.commit()
    if device.is_simulated and get_settings().simulator_enabled:
        get_simulator().attach_from_db(device, db)
    command_service.sync_device_config(db, device)
    return device_out(db, device)


@router.post("/{device_id}/rotate-secret", response_model=DeviceCredentials)
def rotate_secret(device_id: uuid.UUID, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """Issue a new device secret (the old one stops working once the broker is updated)."""
    device = DeviceRepository(db).get_owned(device_id, user.id)
    secret = device_auth.generate_device_secret()
    device.secret_hash = device_auth.hash_device_secret(secret)
    db.commit()
    return _credentials(db, device, secret, _sync_broker(device.device_uid, secret))


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_device(device_id: uuid.UUID, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    repo = DeviceRepository(db)
    device = repo.get_owned(device_id, user.id)
    uid, simulated = device.device_uid, device.is_simulated
    repo.delete(device)
    db.commit()
    if simulated:
        get_simulator().detach(uid)
    elif get_settings().mqtt_passwd_file:
        _sync_broker(uid, None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{device_id}/commands", response_model=List[CommandOut])
def device_commands(device_id: uuid.UUID, limit: int = Query(50, ge=1, le=200),
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    device = DeviceRepository(db).get_owned(device_id, user.id)
    return CommandRepository(db).list_for_device(device.id, limit)


@router.get("/{device_id}/alerts", response_model=List[NotificationOut])
def device_alerts(device_id: uuid.UUID, limit: int = Query(50, ge=1, le=200),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    device = DeviceRepository(db).get_owned(device_id, user.id)
    return NotificationRepository(db).list_for_user(user.id, limit=limit, device_id=device.id)


@router.get("/{device_id}/diagnostics", response_model=DeviceDiagnostics)
def device_diagnostics(device_id: uuid.UUID, user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """Troubleshooting checklist computed from the device's stored state."""
    settings = get_settings()
    device = DeviceRepository(db).get_owned(device_id, user.id)
    now = utcnow()
    items: List[DiagnosticItem] = []
    bus = get_bus()

    if device.is_simulated:
        items.append(DiagnosticItem(check="Device type", status="info",
                                    detail="This is a SIMULATED device (mock mode). No hardware is involved."))
    elif not settings.mqtt_enabled:
        items.append(DiagnosticItem(check="MQTT broker", status="problem",
                                    detail="MQTT is disabled in the backend configuration.",
                                    suggestion="Set MQTT_ENABLED=true and the broker settings in backend/.env."))
    elif not bus.mqtt_connected:
        items.append(DiagnosticItem(check="MQTT broker", status="problem",
                                    detail="The backend is not connected to the MQTT broker.",
                                    suggestion="Check that the broker is running and the backend credentials / "
                                               "CA certificate are correct."))
    else:
        items.append(DiagnosticItem(check="MQTT broker", status="ok", detail="Backend is connected to the broker."))

    if device.last_seen_at is None:
        items.append(DiagnosticItem(
            check="Connectivity", status="problem", detail="The device has never connected.",
            suggestion="Flash the firmware with this device's ID and secret, check the Wi-Fi credentials "
                       "and that the broker password file contains this device."))
    else:
        age = (now - device.last_seen_at).total_seconds()
        if device.status == "online":
            items.append(DiagnosticItem(check="Connectivity", status="ok",
                                        detail=f"Online. Last message {age:.0f} s ago."))
        else:
            items.append(DiagnosticItem(
                check="Connectivity", status="problem", detail=f"Offline. Last message {age / 60:.0f} min ago.",
                suggestion="Check power, Wi-Fi coverage and the router. The controller keeps its local "
                           "safety rules and buffers readings while offline."))

    if device.rssi is not None:
        if device.rssi < -80:
            items.append(DiagnosticItem(check="Wi-Fi signal", status="warning",
                                        detail=f"Weak signal ({device.rssi} dBm).",
                                        suggestion="Move the controller or access point closer, or add an "
                                                   "external antenna / repeater."))
        else:
            items.append(DiagnosticItem(check="Wi-Fi signal", status="ok", detail=f"{device.rssi} dBm."))

    faults = {k: v for k, v in (device.sensor_health or {}).items() if v != "ok"}
    if faults:
        items.append(DiagnosticItem(
            check="Sensors", status="problem", detail="Faulty: " + ", ".join(sorted(faults)) + ".",
            suggestion="Check wiring and supply voltage of the listed sensors "
                       "(docs/hardware/HARDWARE_TESTING.md)."))
    elif device.sensor_health:
        items.append(DiagnosticItem(check="Sensors", status="ok", detail="All sensors report OK."))
    else:
        items.append(DiagnosticItem(check="Sensors", status="info", detail="No sensor health report received yet."))

    reading = SensorRepository(db).latest_for_device(device.id)
    if reading is None:
        items.append(DiagnosticItem(check="Telemetry", status="warning", detail="No sensor readings stored yet."))
    else:
        age = (now - reading.recorded_at).total_seconds()
        stale = age > settings.sensor_stale_after_s
        items.append(DiagnosticItem(
            check="Telemetry", status="warning" if stale else "ok",
            detail=f"Latest reading is {age:.0f} s old." + (" Automatic irrigation is paused while data is stale."
                                                            if stale else "")))

    if device.zone_id is None:
        items.append(DiagnosticItem(check="Zone assignment", status="warning",
                                    detail="The device is not assigned to an irrigation zone.",
                                    suggestion="Assign it to a zone to enable irrigation control."))
    if device.estop_active:
        items.append(DiagnosticItem(check="Emergency stop", status="problem",
                                    detail="Emergency stop is latched; pump and valves are locked off.",
                                    suggestion="Clear the emergency stop on the Irrigation page once it is safe."))
    if device.operating_mode == "offline_failsafe":
        items.append(DiagnosticItem(check="Operating mode", status="warning",
                                    detail="The controller reports offline fail-safe mode."))

    commands = CommandRepository(db).list_for_device(device.id, limit=20)
    unanswered = [c for c in commands if c.status == "expired"]
    if unanswered:
        items.append(DiagnosticItem(
            check="Commands", status="warning",
            detail=f"{len(unanswered)} of the last {len(commands)} commands expired without acknowledgement.",
            suggestion="The device may be losing its connection. Check the Wi-Fi signal and broker logs."))
    return DeviceDiagnostics(device_id=device.id, generated_at=now, items=items)
