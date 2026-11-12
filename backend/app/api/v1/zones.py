"""/api/v1/zones – irrigation zones with thresholds and safety limits."""
from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from ai_engine.data_processing.agronomy import CROPS, SOILS, suggested_thresholds
from app.db.session import get_db
from app.models import User, Zone
from app.repositories.device_repository import DeviceRepository
from app.repositories.farm_repository import CropRecordRepository, FieldRepository, ZoneRepository
from app.schemas.farm import ThresholdSuggestion, ZoneCreate, ZoneOut, ZoneUpdate
from app.security.deps import get_current_user
from app.services import command_service
from app.services.errors import ServiceError

router = APIRouter(prefix="/zones", tags=["zones"])


def _suggestion(soil_type: str, crop: Optional[str]) -> ThresholdSuggestion:
    values = suggested_thresholds(soil_type, crop)
    return ThresholdSuggestion(
        soil_type=soil_type, crop=crop, **values,
        explanation="Minimum = moisture at which the readily available water (FAO-56 depletion fraction p) "
                    "is used up; target = field capacity of the soil type. Values are sensor percentages "
                    "(0 % air-dry, 100 % saturated).",
    )


@router.get("/suggest-thresholds", response_model=ThresholdSuggestion)
def suggest_thresholds(soil_type: str = Query(...), crop: Optional[str] = Query(None),
                       user: User = Depends(get_current_user)):
    if soil_type not in SOILS:
        raise ServiceError(f"Unknown soil type '{soil_type}'", code="invalid_soil_type")
    return _suggestion(soil_type, crop if crop and crop.lower() in CROPS else None)


@router.get("", response_model=List[ZoneOut])
def list_zones(farm_id: Optional[uuid.UUID] = Query(None), field_id: Optional[uuid.UUID] = Query(None),
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return ZoneRepository(db).list_for_owner(user.id, farm_id, field_id)


@router.post("", response_model=ZoneOut, status_code=status.HTTP_201_CREATED)
def create_zone(body: ZoneCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    field = FieldRepository(db).get_owned(body.field_id, user.id)
    data = body.model_dump()
    records = CropRecordRepository(db)
    record = records.get_owned(body.crop_record_id, user.id) if body.crop_record_id else \
        records.active_for_field(field.id)
    if record is not None and record.field_id != field.id:
        raise ServiceError("The crop record belongs to a different field", code="invalid_crop_record")
    data["crop_record_id"] = record.id if record else None
    if data["moisture_min_pct"] is None or data["moisture_target_pct"] is None:
        suggestion = suggested_thresholds(field.soil_type, record.crop.name if record else None)
        if data["moisture_min_pct"] is None:
            data["moisture_min_pct"] = suggestion["moisture_min_pct"]
        if data["moisture_target_pct"] is None:
            data["moisture_target_pct"] = suggestion["moisture_target_pct"]
    if data["moisture_min_pct"] >= data["moisture_target_pct"]:
        raise ServiceError("The minimum moisture must be lower than the target moisture",
                           code="invalid_thresholds")
    zone = ZoneRepository(db).add(Zone(**data))
    db.commit()
    return zone


@router.get("/{zone_id}", response_model=ZoneOut)
def get_zone(zone_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return ZoneRepository(db).get_owned(zone_id, user.id)


@router.patch("/{zone_id}", response_model=ZoneOut)
def update_zone(zone_id: uuid.UUID, body: ZoneUpdate, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    zone = ZoneRepository(db).get_owned(zone_id, user.id)
    changes = body.model_dump(exclude_unset=True)
    clear_baseline = changes.pop("clear_baseline", False)
    if "crop_record_id" in changes and changes["crop_record_id"] is not None:
        record = CropRecordRepository(db).get_owned(changes["crop_record_id"], user.id)
        if record.field_id != zone.field_id:
            raise ServiceError("The crop record belongs to a different field", code="invalid_crop_record")
    for key, value in changes.items():
        if value is None and key not in ("crop_record_id",):
            continue
        setattr(zone, key, value)
    if clear_baseline:
        zone.baseline_daily_litres = None
    if zone.moisture_min_pct >= zone.moisture_target_pct:
        raise ServiceError("The minimum moisture must be lower than the target moisture",
                           code="invalid_thresholds")
    db.commit()
    # Mirror changed safety limits onto the controller so they also apply offline.
    device = DeviceRepository(db).for_zone(zone.id)
    if device is not None:
        command_service.sync_device_config(db, device)
    return zone


@router.delete("/{zone_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_zone(zone_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = ZoneRepository(db)
    repo.delete(repo.get_owned(zone_id, user.id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
