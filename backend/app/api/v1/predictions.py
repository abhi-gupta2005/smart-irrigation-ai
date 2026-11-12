"""/api/v1/predictions – ML water-requirement prediction."""
from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import User
from app.repositories.farm_repository import ZoneRepository
from app.repositories.operations_repository import PredictionRepository
from app.schemas.operations import PredictionOut
from app.security.deps import get_current_user
from app.services import prediction_service

router = APIRouter(prefix="/predictions", tags=["predictions"])


@router.get("/models", response_model=dict)
def model_info(user: User = Depends(get_current_user)):
    """Active model version, how it compares with the other models and the ET baseline, and its
    limitations. All metrics come from the training run's metadata file."""
    return prediction_service.predictor().status()


@router.post("/zones/{zone_id}", response_model=PredictionOut, status_code=status.HTTP_201_CREATED)
def predict_zone(zone_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Run a prediction for a zone now and log it."""
    zone = ZoneRepository(db).get_owned(zone_id, user.id)
    prediction = prediction_service.predict_for_zone(db, zone, user.id)
    db.commit()
    return prediction


@router.get("", response_model=List[PredictionOut])
def list_predictions(zone_id: Optional[uuid.UUID] = Query(None), limit: int = Query(30, ge=1, le=200),
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if zone_id:
        ZoneRepository(db).get_owned(zone_id, user.id)
    return PredictionRepository(db).list_for_owner(user.id, zone_id, limit)


@router.get("/{prediction_id}", response_model=PredictionOut)
def get_prediction(prediction_id: uuid.UUID, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    return PredictionRepository(db).get_owned(prediction_id, user.id)
