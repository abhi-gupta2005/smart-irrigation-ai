"""/api/v1/ai – camera-based crop identification and crop-health screening."""
from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from ai_engine.crop_health.analyzer import ANALYZER_VERSION, DISCLAIMER
from app.api.presenters import analysis_out
from app.config.settings import get_settings
from app.db.session import get_db
from app.models import User
from app.repositories.farm_repository import FarmRepository, FieldRepository
from app.repositories.operations_repository import AnalysisRepository
from app.schemas.operations import AnalysisOut
from app.security.deps import get_current_user
from app.services import crop_analysis_service
from app.services.errors import ServiceError
from app.services.storage import get_storage

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/models", response_model=dict)
def model_status(user: User = Depends(get_current_user)):
    """Which AI components are active. Crop identification is inactive until a model is trained."""
    return {
        "crop_identification": crop_analysis_service.identifier().status(),
        "crop_health": {"available": True, "version": ANALYZER_VERSION,
                        "method": "OpenCV colour / shape analysis (no training required)",
                        "disclaimer": DISCLAIMER},
    }


@router.post("/analyses", response_model=AnalysisOut, status_code=status.HTTP_202_ACCEPTED)
async def submit_image(background: BackgroundTasks, file: UploadFile = File(...),
                       farm_id: uuid.UUID = Form(...), field_id: uuid.UUID = Form(...),
                       captured_via: str = Form("upload"), user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """Upload a crop photo (camera capture or file). Analysis runs asynchronously – poll the result."""
    farm = FarmRepository(db).get_owned(farm_id, user.id)
    field = FieldRepository(db).get_owned(field_id, user.id)
    if field.farm_id != farm.id:
        raise ServiceError("The field does not belong to the selected farm", code="field_farm_mismatch")
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    analysis = crop_analysis_service.create_analysis(db, user, farm, field, data, file.filename or "",
                                                     captured_via)
    background.add_task(crop_analysis_service.process_analysis, analysis.id)
    return analysis_out(analysis)


@router.get("/analyses", response_model=List[AnalysisOut])
def list_analyses(farm_id: Optional[uuid.UUID] = Query(None), field_id: Optional[uuid.UUID] = Query(None),
                  limit: int = Query(30, ge=1, le=100), user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    return [analysis_out(a) for a in AnalysisRepository(db).list_for_owner(user.id, farm_id, field_id, limit)]


@router.get("/analyses/{analysis_id}", response_model=AnalysisOut)
def get_analysis(analysis_id: uuid.UUID, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    return analysis_out(AnalysisRepository(db).get_owned(analysis_id, user.id))


@router.delete("/analyses/{analysis_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_analysis(analysis_id: uuid.UUID, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    crop_analysis_service.delete_analysis(db, AnalysisRepository(db).get_owned(analysis_id, user.id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/images/{image_id}", responses={200: {"content": {"image/*": {}}}})
def get_image(image_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Return the stored photograph. Only the owner can read it."""
    image = AnalysisRepository(db).get_image_owned(image_id, user.id)
    data = get_storage().load(image.storage_path)
    return Response(content=data, media_type=image.content_type,
                    headers={"Cache-Control": "private, max-age=3600"})
