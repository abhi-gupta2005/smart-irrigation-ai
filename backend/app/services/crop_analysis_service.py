"""Camera-based crop analysis: store the photo, then analyse it asynchronously.

Flow:  POST /ai/analyses  ->  image validated + stored, analysis row created (pending)
       background task    ->  processing -> completed | failed
       GET /ai/analyses/{id} is polled by the UI for the status.
"""
from __future__ import annotations

import logging
import uuid
from typing import Optional

from sqlalchemy.orm import Session

from ai_engine.crop_health.analyzer import (
    ANALYZER_VERSION, analyze_health, decode_image, visual_characteristics,
)
from ai_engine.crop_identification.classifier import get_identifier
from app.config.settings import get_settings
from app.db.session import session_scope
from app.models import AIAnalysis, CropImage, Farm, Field, User, utcnow
from app.repositories.farm_repository import CropRecordRepository
from app.services.errors import ServiceError
from app.services.notification_service import notify
from app.services.storage import get_storage

log = logging.getLogger(__name__)

# magic bytes -> (content type, extension)
_SIGNATURES = [
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
]
MIN_SIDE_PX = 64
MAX_SIDE_PX = 12_000


def sniff_image_type(data: bytes) -> Optional[tuple[str, str]]:
    for signature, content_type, ext in _SIGNATURES:
        if data.startswith(signature):
            return content_type, ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


def identifier():
    return get_identifier(get_settings().model_dir)


def create_analysis(db: Session, user: User, farm: Farm, field: Field, data: bytes, filename: str,
                    captured_via: str) -> AIAnalysis:
    settings = get_settings()
    if not data:
        raise ServiceError("The uploaded file is empty", code="empty_file")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ServiceError(f"Image is larger than {settings.max_upload_mb} MB", code="file_too_large")
    kind = sniff_image_type(data)  # the declared Content-Type is not trusted
    if kind is None:
        raise ServiceError("Unsupported file type. Upload a JPEG, PNG or WebP image.", code="unsupported_type")
    try:
        image = decode_image(data)
    except ValueError as exc:
        raise ServiceError("The file could not be read as an image.", code="invalid_image") from exc
    height, width = image.shape[:2]
    if min(height, width) < MIN_SIDE_PX or max(height, width) > MAX_SIDE_PX:
        raise ServiceError("Image dimensions are outside the supported range.", code="invalid_dimensions")

    content_type, ext = kind
    image_id = uuid.uuid4()
    key = f"{user.id}/{farm.id}/{field.id}/{image_id}.{ext}"
    storage = get_storage()
    storage.save(key, data, content_type)
    record = CropImage(
        id=image_id, owner_id=user.id, farm_id=farm.id, field_id=field.id, storage_provider=storage.name,
        storage_path=key, original_filename=(filename or "")[:255], content_type=content_type,
        size_bytes=len(data), width=width, height=height,
        captured_via=captured_via if captured_via in ("camera", "upload") else "upload",
    )
    analysis = AIAnalysis(image=record, owner_id=user.id, status="pending")
    db.add_all([record, analysis])
    db.commit()
    return analysis


def process_analysis(analysis_id: uuid.UUID) -> None:
    """Background task: run image quality, crop identification and health screening."""
    try:
        with session_scope() as db:
            analysis = db.get(AIAnalysis, analysis_id)
            if analysis is None or analysis.status not in ("pending", "processing"):
                return
            analysis.status = "processing"
            analysis.started_at = utcnow()
            storage_path = analysis.image.storage_path
            field_id = analysis.image.field_id
            farm_id = analysis.image.farm_id
            owner_id = analysis.owner_id

        image = decode_image(get_storage().load(storage_path))
        health = analyze_health(image)
        identification = identifier().identify(image)
        identification["visual_characteristics"] = visual_characteristics(image)

        with session_scope() as db:
            analysis = db.get(AIAnalysis, analysis_id)
            if analysis is None:
                return
            record = CropRecordRepository(db).active_for_field(field_id)
            identification["registered_crop"] = (
                {"name": record.crop.name, "category": record.crop.category,
                 "note": "Crop registered for this field by the user (not an AI result)."}
                if record else None
            )
            analysis.image_quality = health.pop("image_quality")
            analysis.health_report = health
            analysis.crop_identification = identification
            analysis.overall_health = health.get("overall", "unknown")
            analysis.model_versions = {
                "health_analyzer": ANALYZER_VERSION,
                "crop_identification": identification.get("model_version") or "not_trained",
            }
            analysis.status = "completed"
            analysis.completed_at = utcnow()
            if analysis.overall_health in ("needs_attention", "possible_concern"):
                field = db.get(Field, field_id)
                labels = ", ".join(o["label"].lower() for o in health.get("observations", [])[:3])
                notify(db, user_id=owner_id, type="crop_health_warning", farm_id=farm_id,
                       severity="warning" if analysis.overall_health == "possible_concern" else "info",
                       title=f"Crop image of '{field.name if field else 'field'}' shows visible symptoms",
                       message=f"Observed: {labels}. This is a visual screening, not a diagnosis – "
                               "open the report for the recommended inspection steps.",
                       data={"analysis_id": str(analysis.id)})
    except Exception as exc:
        log.exception("Crop analysis %s failed", analysis_id)
        try:
            with session_scope() as db:
                analysis = db.get(AIAnalysis, analysis_id)
                if analysis is not None:
                    analysis.status = "failed"
                    analysis.error = f"{exc.__class__.__name__}: {exc}"[:500]
                    analysis.completed_at = utcnow()
        except Exception:  # pragma: no cover
            log.exception("Could not record the failure of analysis %s", analysis_id)


def delete_analysis(db: Session, analysis: AIAnalysis) -> None:
    image: CropImage = analysis.image
    try:
        get_storage().delete(image.storage_path)
    except Exception:  # storage cleanup is best-effort; the database row is authoritative
        log.exception("Could not delete stored image %s", image.storage_path)
    db.delete(image)  # cascades to its analyses
    db.commit()
