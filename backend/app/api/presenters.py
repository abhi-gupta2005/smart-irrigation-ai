"""Convert ORM objects into response schemas that need computed fields."""
from __future__ import annotations

from datetime import date
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AIAnalysis, CropRecord, Device, Farm, Field, IrrigationSchedule, UserSettings, Zone, utcnow,
)
from app.schemas.auth import NotificationPref, UserSettingsOut
from app.schemas.device import DeviceOut
from app.schemas.farm import CropRecordOut, FarmDetail, FarmOut, FieldDetail, FieldOut, ZoneOut
from app.schemas.operations import AnalysisOut, ScheduleOut
from app.services import email_service
from app.services.notification_service import effective_prefs
from app.services.prediction_service import crop_age, farm_tz


def crop_record_out(record: CropRecord, today: Optional[date] = None) -> CropRecordOut:
    today = today or utcnow().date()
    das, stage, source = crop_age(record, today)
    return CropRecordOut(
        id=record.id, field_id=record.field_id, crop_id=record.crop_id, crop_name=record.crop.name,
        crop_category=record.crop.category, planting_date=record.planting_date,
        growth_stage=record.growth_stage, current_growth_stage=stage, growth_stage_source=source,
        days_after_planting=max(0, (today - record.planting_date).days),
        expected_harvest_date=record.expected_harvest_date, is_active=record.is_active, notes=record.notes,
    )


def farm_out(db: Session, farm: Farm) -> FarmOut:
    out = FarmOut.model_validate(farm)
    out.field_count = db.scalar(select(func.count(Field.id)).where(Field.farm_id == farm.id)) or 0
    zone_ids = select(Zone.id).join(Field, Zone.field_id == Field.id).where(Field.farm_id == farm.id)
    out.zone_count = db.scalar(select(func.count()).select_from(zone_ids.subquery())) or 0
    out.device_count = db.scalar(select(func.count(Device.id)).where(Device.zone_id.in_(zone_ids))) or 0
    return out


def farm_detail(db: Session, farm: Farm) -> FarmDetail:
    base = farm_out(db, farm)
    today = utcnow().astimezone(farm_tz(farm)).date()
    fields = []
    for field in farm.fields:
        fields.append(FieldDetail(
            **FieldOut.model_validate(field).model_dump(),
            zones=[ZoneOut.model_validate(z) for z in field.zones],
            crop_records=[crop_record_out(r, today) for r in field.crop_records],
        ))
    return FarmDetail(**base.model_dump(), fields=fields)


def device_out(db: Session, device: Device) -> DeviceOut:
    out = DeviceOut.model_validate(device)
    if device.zone_id:
        zone = db.get(Zone, device.zone_id)
        if zone is not None:
            field = db.get(Field, zone.field_id)
            farm = db.get(Farm, field.farm_id) if field else None
            out.zone_name = zone.name
            out.farm_id = farm.id if farm else None
            out.farm_name = farm.name if farm else None
    return out


def analysis_out(analysis: AIAnalysis) -> AnalysisOut:
    image = analysis.image
    return AnalysisOut(
        id=analysis.id, image_id=analysis.image_id, farm_id=image.farm_id, field_id=image.field_id,
        status=analysis.status, overall_health=analysis.overall_health,
        image_quality=analysis.image_quality or {}, crop_identification=analysis.crop_identification or {},
        health_report=analysis.health_report or {}, model_versions=analysis.model_versions or {},
        error=analysis.error, created_at=analysis.created_at, completed_at=analysis.completed_at,
        image_width=image.width, image_height=image.height, captured_via=image.captured_via,
        original_filename=image.original_filename,
    )


def schedule_out(schedule: IrrigationSchedule) -> ScheduleOut:
    return ScheduleOut(
        id=schedule.id, zone_id=schedule.zone_id, name=schedule.name,
        days_of_week=list(schedule.days_of_week or []),
        start_time=f"{schedule.start_minute // 60:02d}:{schedule.start_minute % 60:02d}",
        duration_s=schedule.duration_s, enabled=schedule.enabled, last_run_at=schedule.last_run_at,
    )


def settings_out(settings: UserSettings) -> UserSettingsOut:
    return UserSettingsOut(
        timezone=settings.timezone, email_notifications=settings.email_notifications,
        email_delivery_configured=email_service.smtp_configured(),
        high_temperature_c=settings.high_temperature_c, dashboard_refresh_s=settings.dashboard_refresh_s,
        notification_prefs={k: NotificationPref(**v) for k, v in effective_prefs(settings).items()},
    )
