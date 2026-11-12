"""Farm / field / zone / crop repositories (owner-scoped)."""
from __future__ import annotations

import uuid
from typing import List, Optional

from sqlalchemy import func, select

from app.models import Crop, CropRecord, Device, Farm, Field, Zone

from .base import Repository


class FarmRepository(Repository[Farm]):
    model = Farm
    label = "Farm"

    def list_for_owner(self, owner_id: uuid.UUID) -> List[Farm]:
        return list(self.db.scalars(select(Farm).where(Farm.owner_id == owner_id).order_by(Farm.created_at)))

    def get_owned(self, farm_id: uuid.UUID, owner_id: uuid.UUID) -> Farm:
        return self._or_404(
            self.db.scalar(select(Farm).where(Farm.id == farm_id, Farm.owner_id == owner_id))
        )

    def counts(self, owner_id: uuid.UUID) -> dict:
        farms = self.db.scalar(select(func.count(Farm.id)).where(Farm.owner_id == owner_id)) or 0
        fields = self.db.scalar(
            select(func.count(Field.id)).join(Farm).where(Farm.owner_id == owner_id)
        ) or 0
        zones = self.db.scalar(
            select(func.count(Zone.id)).join(Field).join(Farm).where(Farm.owner_id == owner_id)
        ) or 0
        devices = self.db.scalar(select(func.count(Device.id)).where(Device.owner_id == owner_id)) or 0
        online = self.db.scalar(
            select(func.count(Device.id)).where(Device.owner_id == owner_id, Device.status == "online")
        ) or 0
        return {"farms": farms, "fields": fields, "zones": zones, "devices": devices,
                "devices_online": online}


class FieldRepository(Repository[Field]):
    model = Field
    label = "Field"

    def list_for_owner(self, owner_id: uuid.UUID, farm_id: Optional[uuid.UUID] = None) -> List[Field]:
        stmt = select(Field).join(Farm).where(Farm.owner_id == owner_id).order_by(Field.created_at)
        if farm_id:
            stmt = stmt.where(Field.farm_id == farm_id)
        return list(self.db.scalars(stmt))

    def get_owned(self, field_id: uuid.UUID, owner_id: uuid.UUID) -> Field:
        return self._or_404(
            self.db.scalar(
                select(Field).join(Farm).where(Field.id == field_id, Farm.owner_id == owner_id)
            )
        )


class ZoneRepository(Repository[Zone]):
    model = Zone
    label = "Zone"

    def list_for_owner(self, owner_id: uuid.UUID, farm_id: Optional[uuid.UUID] = None,
                       field_id: Optional[uuid.UUID] = None) -> List[Zone]:
        stmt = (
            select(Zone).join(Field, Zone.field_id == Field.id).join(Farm, Field.farm_id == Farm.id)
            .where(Farm.owner_id == owner_id).order_by(Zone.created_at)
        )
        if farm_id:
            stmt = stmt.where(Field.farm_id == farm_id)
        if field_id:
            stmt = stmt.where(Zone.field_id == field_id)
        return list(self.db.scalars(stmt))

    def get_owned(self, zone_id: uuid.UUID, owner_id: uuid.UUID) -> Zone:
        return self._or_404(
            self.db.scalar(
                select(Zone).join(Field, Zone.field_id == Field.id).join(Farm, Field.farm_id == Farm.id)
                .where(Zone.id == zone_id, Farm.owner_id == owner_id)
            )
        )

    def list_by_mode(self, mode: str) -> List[Zone]:
        return list(self.db.scalars(select(Zone).where(Zone.irrigation_mode == mode)))


class CropRepository(Repository[Crop]):
    model = Crop
    label = "Crop"

    def list_all(self) -> List[Crop]:
        return list(self.db.scalars(select(Crop).order_by(Crop.name)))

    def get_by_name(self, name: str) -> Optional[Crop]:
        return self.db.scalar(select(Crop).where(func.lower(Crop.name) == name.strip().lower()))


class CropRecordRepository(Repository[CropRecord]):
    model = CropRecord
    label = "Crop record"

    def list_for_owner(self, owner_id: uuid.UUID, field_id: Optional[uuid.UUID] = None) -> List[CropRecord]:
        stmt = (
            select(CropRecord).join(Field, CropRecord.field_id == Field.id)
            .join(Farm, Field.farm_id == Farm.id).where(Farm.owner_id == owner_id)
            .order_by(CropRecord.planting_date.desc())
        )
        if field_id:
            stmt = stmt.where(CropRecord.field_id == field_id)
        return list(self.db.scalars(stmt))

    def get_owned(self, record_id: uuid.UUID, owner_id: uuid.UUID) -> CropRecord:
        return self._or_404(
            self.db.scalar(
                select(CropRecord).join(Field, CropRecord.field_id == Field.id)
                .join(Farm, Field.farm_id == Farm.id)
                .where(CropRecord.id == record_id, Farm.owner_id == owner_id)
            )
        )

    def active_for_field(self, field_id: uuid.UUID) -> Optional[CropRecord]:
        return self.db.scalar(
            select(CropRecord).where(CropRecord.field_id == field_id, CropRecord.is_active.is_(True))
            .order_by(CropRecord.planting_date.desc())
        )
