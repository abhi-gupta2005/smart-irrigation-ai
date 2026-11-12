"""Create, publish and track device commands.

Every command has a unique id (UUID) and an expiry time. The device acknowledges it on
``.../ack`` (accepted -> completed, or rejected / failed); commands that are never
acknowledged are marked ``expired`` by the command-expiry worker.
"""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Optional

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.models import Device, DeviceCommand, Zone, utcnow
from app.mqtt.bus import get_bus
from app.mqtt.payloads import CommandPayload

log = logging.getLogger(__name__)


def issue_command(
    db: Session,
    device: Device,
    command_type: str,
    *,
    zone_id: Optional[uuid.UUID] = None,
    params: Optional[dict] = None,
    issued_by: str = "user",
    user_id: Optional[uuid.UUID] = None,
    ttl_s: Optional[int] = None,
) -> DeviceCommand:
    """Persist a command, then publish it. The row is committed BEFORE publishing so that a
    fast acknowledgement can always find it."""
    settings = get_settings()
    params = dict(params or {})
    now = utcnow()
    ttl = ttl_s if ttl_s is not None else settings.command_ttl_s
    command = DeviceCommand(
        device_id=device.id,
        zone_id=zone_id or device.zone_id,
        issued_by_user_id=user_id,
        issued_by=issued_by,
        command_type=command_type,
        payload=params,
        status="pending",
        issued_at=now,
        expires_at=now + timedelta(seconds=ttl),
    )
    db.add(command)
    db.commit()

    wire = CommandPayload(
        command_id=command.id,
        type=command_type,
        zone_id=str(command.zone_id) if command.zone_id else None,
        valve=int(params.get("valve", 0)),
        duration_s=params.get("duration_s"),
        max_litres=params.get("max_litres"),
        config=params.get("config"),
        issued_at=int(now.timestamp()),
        expires_at=int(command.expires_at.timestamp()),
    ).to_wire()

    published = get_bus().publish_command(device.device_uid, wire)
    if published:
        # Conditional update: the acknowledgement may already have advanced the status.
        db.execute(
            update(DeviceCommand)
            .where(DeviceCommand.id == command.id, DeviceCommand.status == "pending")
            .values(status="sent", sent_at=utcnow())
        )
    else:
        db.execute(
            update(DeviceCommand)
            .where(DeviceCommand.id == command.id, DeviceCommand.status == "pending")
            .values(status="failed", reason="transport_unavailable", completed_at=utcnow())
        )
        log.warning("Command %s (%s) for %s could not be published", command.id, command_type,
                    device.device_uid)
    db.commit()
    db.refresh(command)
    return command


def device_config_for_zone(zone: Zone) -> dict:
    """Safety limits mirrored onto the ESP32 so they still apply without the cloud."""
    return {
        "max_duration_s": float(zone.max_duration_s),
        "max_litres": float(zone.max_litres_per_event),
        "min_tank_pct": float(zone.min_tank_level_pct),
        "moisture_min_pct": float(zone.moisture_min_pct),
        "moisture_target_pct": float(zone.moisture_target_pct),
        "min_interval_min": float(zone.min_interval_minutes),
    }


def sync_device_config(db: Session, device: Device) -> Optional[DeviceCommand]:
    """Push the zone's safety limits to the device (no-op when unassigned or unreachable)."""
    if device.zone_id is None:
        return None
    zone = db.get(Zone, device.zone_id)
    if zone is None or not get_bus().can_reach(device.device_uid):
        return None
    return issue_command(db, device, "set_config", zone_id=zone.id,
                         params={"config": device_config_for_zone(zone)}, issued_by="system")
