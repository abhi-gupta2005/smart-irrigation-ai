"""/api/v1/crops – crop catalogue and crop records (crop type, planting date, growth stage)."""
from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.presenters import crop_record_out
from app.db.session import get_db
from app.models import CropRecord, User, utcnow
from app.repositories.farm_repository import CropRecordRepository, CropRepository, FieldRepository
from app.schemas.farm import CropOut, CropRecordCreate, CropRecordOut, CropRecordUpdate
from app.security.deps import get_current_user
from app.services.errors import NotFoundError, ServiceError

router = APIRouter(prefix="/crops", tags=["crops"])


@router.get("", response_model=List[CropOut])
def list_crops(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Crop catalogue with FAO-56 coefficients."""
    return CropRepository(db).list_all()


@router.get("/records", response_model=List[CropRecordOut])
def list_records(field_id: Optional[uuid.UUID] = Query(None), user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    return [crop_record_out(r) for r in CropRecordRepository(db).list_for_owner(user.id, field_id)]


def _deactivate_others(db: Session, record: CropRecord) -> None:
    for other in db.scalars(select(CropRecord).where(CropRecord.field_id == record.field_id,
                                                     CropRecord.id != record.id,
                                                     CropRecord.is_active.is_(True))):
        other.is_active = False


@router.post("/records", response_model=CropRecordOut, status_code=status.HTTP_201_CREATED)
def create_record(body: CropRecordCreate, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    field = FieldRepository(db).get_owned(body.field_id, user.id)
    if CropRepository(db).get(body.crop_id) is None:
        raise NotFoundError("Crop not found")
    if body.planting_date > utcnow().date():
        raise ServiceError("The planting date cannot be in the future", code="invalid_planting_date")
    record = CropRecordRepository(db).add(CropRecord(is_active=True, **body.model_dump()))
    _deactivate_others(db, record)  # one active crop per field
    for zone in field.zones:
        if zone.crop_record_id is None or not zone.crop_record or not zone.crop_record.is_active:
            zone.crop_record_id = record.id
    db.commit()
    db.refresh(record)
    return crop_record_out(record)


@router.patch("/records/{record_id}", response_model=CropRecordOut)
def update_record(record_id: uuid.UUID, body: CropRecordUpdate, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    record = CropRecordRepository(db).get_owned(record_id, user.id)
    changes = body.model_dump(exclude_unset=True)
    if changes.pop("clear_growth_stage", False):
        record.growth_stage = None
    if "crop_id" in changes and changes["crop_id"] is not None \
            and CropRepository(db).get(changes["crop_id"]) is None:
        raise NotFoundError("Crop not found")
    if changes.get("planting_date") and changes["planting_date"] > utcnow().date():
        raise ServiceError("The planting date cannot be in the future", code="invalid_planting_date")
    for key, value in changes.items():
        if value is not None:
            setattr(record, key, value)
    if record.is_active:
        _deactivate_others(db, record)
    db.commit()
    db.refresh(record)
    return crop_record_out(record)


@router.delete("/records/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_record(record_id: uuid.UUID, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    repo = CropRecordRepository(db)
    repo.delete(repo.get_owned(record_id, user.id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
