"""Device, sensor-reading and command repositories."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional, Sequence

from sqlalchemy import select

from app.models import Device, DeviceCommand, SensorReading

from .base import Repository


class DeviceRepository(Repository[Device]):
    model = Device
    label = "Device"

    def list_for_owner(self, owner_id: uuid.UUID, zone_ids: Optional[Sequence[uuid.UUID]] = None) -> List[Device]:
        stmt = select(Device).where(Device.owner_id == owner_id).order_by(Device.created_at)
        if zone_ids is not None:
            stmt = stmt.where(Device.zone_id.in_(list(zone_ids)))
        return list(self.db.scalars(stmt))

    def get_owned(self, device_id: uuid.UUID, owner_id: uuid.UUID) -> Device:
        return self._or_404(
            self.db.scalar(select(Device).where(Device.id == device_id, Device.owner_id == owner_id))
        )

    def get_by_uid(self, device_uid: str) -> Optional[Device]:
        return self.db.scalar(select(Device).where(Device.device_uid == device_uid))

    def for_zone(self, zone_id: uuid.UUID) -> Optional[Device]:
        """The controller attached to a zone (most recently seen first)."""
        return self.db.scalar(
            select(Device).where(Device.zone_id == zone_id)
            .order_by(Device.last_seen_at.desc().nulls_last(), Device.created_at)
        )


class SensorRepository(Repository[SensorReading]):
    model = SensorReading
    label = "Sensor reading"

    def latest_for_device(self, device_id: uuid.UUID) -> Optional[SensorReading]:
        return self.db.scalar(
            select(SensorReading).where(SensorReading.device_id == device_id)
            .order_by(SensorReading.recorded_at.desc()).limit(1)
        )

    def latest_for_zone(self, zone_id: uuid.UUID) -> Optional[SensorReading]:
        return self.db.scalar(
            select(SensorReading).where(SensorReading.zone_id == zone_id)
            .order_by(SensorReading.recorded_at.desc()).limit(1)
        )

    def recent_for_device(self, device_id: uuid.UUID, limit: int = 5) -> List[SensorReading]:
        return list(
            self.db.scalars(
                select(SensorReading).where(SensorReading.device_id == device_id)
                .order_by(SensorReading.recorded_at.desc()).limit(limit)
            )
        )

    def history(self, *, device_ids: Sequence[uuid.UUID], start: datetime, end: datetime,
                limit: int = 5000) -> List[SensorReading]:
        if not device_ids:
            return []
        rows = self.db.scalars(
            select(SensorReading)
            .where(SensorReading.device_id.in_(list(device_ids)), SensorReading.recorded_at >= start,
                   SensorReading.recorded_at <= end)
            .order_by(SensorReading.recorded_at.desc()).limit(limit)
        )
        return list(reversed(list(rows)))


class CommandRepository(Repository[DeviceCommand]):
    model = DeviceCommand
    label = "Command"

    def list_for_device(self, device_id: uuid.UUID, limit: int = 50) -> List[DeviceCommand]:
        return list(
            self.db.scalars(
                select(DeviceCommand).where(DeviceCommand.device_id == device_id)
                .order_by(DeviceCommand.issued_at.desc()).limit(limit)
            )
        )

    def open_commands(self) -> List[DeviceCommand]:
        return list(
            self.db.scalars(
                select(DeviceCommand).where(DeviceCommand.status.in_(("pending", "sent", "accepted")))
            )
        )
