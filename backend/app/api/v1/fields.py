"""/api/v1/fields"""
from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import Field, User
from app.repositories.farm_repository import FarmRepository, FieldRepository
from app.schemas.farm import FieldCreate, FieldOut, FieldUpdate
from app.security.deps import get_current_user

router = APIRouter(prefix="/fields", tags=["fields"])


@router.get("", response_model=List[FieldOut])
def list_fields(farm_id: Optional[uuid.UUID] = Query(None), user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    return FieldRepository(db).list_for_owner(user.id, farm_id)


@router.post("", response_model=FieldOut, status_code=status.HTTP_201_CREATED)
def create_field(body: FieldCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    FarmRepository(db).get_owned(body.farm_id, user.id)  # ownership check
    field = FieldRepository(db).add(Field(**body.model_dump()))
    db.commit()
    return field


@router.get("/{field_id}", response_model=FieldOut)
def get_field(field_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return FieldRepository(db).get_owned(field_id, user.id)


@router.patch("/{field_id}", response_model=FieldOut)
def update_field(field_id: uuid.UUID, body: FieldUpdate, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    field = FieldRepository(db).get_owned(field_id, user.id)
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(field, key, value)
    db.commit()
    return field


@router.delete("/{field_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_field(field_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = FieldRepository(db)
    repo.delete(repo.get_owned(field_id, user.id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
