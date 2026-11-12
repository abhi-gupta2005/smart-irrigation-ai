"""Irrigation, prediction, analysis, weather and notification repositories."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional, Sequence

from sqlalchemy import func, select, update

from app.models import (
    AIAnalysis, CropImage, IrrigationEvent, IrrigationSchedule, MLPrediction, Notification,
    WeatherRecord,
)

from .base import Repository


class IrrigationRepository(Repository[IrrigationEvent]):
    model = IrrigationEvent
    label = "Irrigation event"

    def events(self, zone_ids: Sequence[uuid.UUID], start: Optional[datetime] = None,
               end: Optional[datetime] = None, limit: int = 200) -> List[IrrigationEvent]:
        if not zone_ids:
            return []
        stmt = select(IrrigationEvent).where(IrrigationEvent.zone_id.in_(list(zone_ids)))
        if start:
            stmt = stmt.where(IrrigationEvent.requested_at >= start)
        if end:
            stmt = stmt.where(IrrigationEvent.requested_at <= end)
        return list(self.db.scalars(stmt.order_by(IrrigationEvent.requested_at.desc()).limit(limit)))

    def active_for_zone(self, zone_id: uuid.UUID) -> Optional[IrrigationEvent]:
        return self.db.scalar(
            select(IrrigationEvent)
            .where(IrrigationEvent.zone_id == zone_id, IrrigationEvent.status.in_(("requested", "running")))
            .order_by(IrrigationEvent.requested_at.desc())
        )

    def last_completed(self, zone_id: uuid.UUID) -> Optional[IrrigationEvent]:
        return self.db.scalar(
            select(IrrigationEvent)
            .where(IrrigationEvent.zone_id == zone_id, IrrigationEvent.status.in_(("completed", "aborted")),
                   IrrigationEvent.ended_at.is_not(None))
            .order_by(IrrigationEvent.ended_at.desc())
        )

    def litres_since(self, zone_id: uuid.UUID, since: datetime) -> float:
        total = self.db.scalar(
            select(func.coalesce(func.sum(IrrigationEvent.actual_litres), 0.0))
            .where(IrrigationEvent.zone_id == zone_id, IrrigationEvent.requested_at >= since)
        )
        return float(total or 0.0)

    def by_command(self, command_id: uuid.UUID) -> Optional[IrrigationEvent]:
        return self.db.scalar(select(IrrigationEvent).where(IrrigationEvent.command_id == command_id))


class ScheduleRepository(Repository[IrrigationSchedule]):
    model = IrrigationSchedule
    label = "Schedule"

    def for_zones(self, zone_ids: Sequence[uuid.UUID]) -> List[IrrigationSchedule]:
        if not zone_ids:
            return []
        return list(
            self.db.scalars(
                select(IrrigationSchedule).where(IrrigationSchedule.zone_id.in_(list(zone_ids)))
                .order_by(IrrigationSchedule.start_minute)
            )
        )

    def enabled(self) -> List[IrrigationSchedule]:
        return list(self.db.scalars(select(IrrigationSchedule).where(IrrigationSchedule.enabled.is_(True))))


class PredictionRepository(Repository[MLPrediction]):
    model = MLPrediction
    label = "Prediction"

    def list_for_owner(self, owner_id: uuid.UUID, zone_id: Optional[uuid.UUID] = None,
                       limit: int = 50) -> List[MLPrediction]:
        stmt = select(MLPrediction).where(MLPrediction.owner_id == owner_id)
        if zone_id:
            stmt = stmt.where(MLPrediction.zone_id == zone_id)
        return list(self.db.scalars(stmt.order_by(MLPrediction.created_at.desc()).limit(limit)))

    def get_owned(self, prediction_id: uuid.UUID, owner_id: uuid.UUID) -> MLPrediction:
        return self._or_404(
            self.db.scalar(
                select(MLPrediction).where(MLPrediction.id == prediction_id, MLPrediction.owner_id == owner_id)
            )
        )

    def latest_for_zone(self, zone_id: uuid.UUID) -> Optional[MLPrediction]:
        return self.db.scalar(
            select(MLPrediction).where(MLPrediction.zone_id == zone_id)
            .order_by(MLPrediction.created_at.desc()).limit(1)
        )


class AnalysisRepository(Repository[AIAnalysis]):
    model = AIAnalysis
    label = "Analysis"

    def list_for_owner(self, owner_id: uuid.UUID, farm_id: Optional[uuid.UUID] = None,
                       field_id: Optional[uuid.UUID] = None, limit: int = 50) -> List[AIAnalysis]:
        stmt = select(AIAnalysis).join(CropImage).where(AIAnalysis.owner_id == owner_id)
        if farm_id:
            stmt = stmt.where(CropImage.farm_id == farm_id)
        if field_id:
            stmt = stmt.where(CropImage.field_id == field_id)
        return list(self.db.scalars(stmt.order_by(AIAnalysis.created_at.desc()).limit(limit)))

    def get_owned(self, analysis_id: uuid.UUID, owner_id: uuid.UUID) -> AIAnalysis:
        return self._or_404(
            self.db.scalar(
                select(AIAnalysis).where(AIAnalysis.id == analysis_id, AIAnalysis.owner_id == owner_id)
            )
        )

    def get_image_owned(self, image_id: uuid.UUID, owner_id: uuid.UUID) -> CropImage:
        image = self.db.scalar(
            select(CropImage).where(CropImage.id == image_id, CropImage.owner_id == owner_id)
        )
        if image is None:
            from app.services.errors import NotFoundError

            raise NotFoundError("Image not found")
        return image


class WeatherRepository(Repository[WeatherRecord]):
    model = WeatherRecord
    label = "Weather record"

    def latest_for_farm(self, farm_id: uuid.UUID) -> Optional[WeatherRecord]:
        return self.db.scalar(
            select(WeatherRecord).where(WeatherRecord.farm_id == farm_id)
            .order_by(WeatherRecord.fetched_at.desc()).limit(1)
        )

    def history(self, farm_id: uuid.UUID, since: datetime, limit: int = 500) -> List[WeatherRecord]:
        return list(
            self.db.scalars(
                select(WeatherRecord)
                .where(WeatherRecord.farm_id == farm_id, WeatherRecord.fetched_at >= since)
                .order_by(WeatherRecord.fetched_at).limit(limit)
            )
        )


class NotificationRepository(Repository[Notification]):
    model = Notification
    label = "Notification"

    def list_for_user(self, user_id: uuid.UUID, unread_only: bool = False, limit: int = 50,
                      offset: int = 0, device_id: Optional[uuid.UUID] = None) -> List[Notification]:
        stmt = select(Notification).where(Notification.user_id == user_id)
        if unread_only:
            stmt = stmt.where(Notification.is_read.is_(False))
        if device_id:
            stmt = stmt.where(Notification.device_id == device_id)
        return list(
            self.db.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit).offset(offset))
        )

    def unread_count(self, user_id: uuid.UUID) -> int:
        return int(
            self.db.scalar(
                select(func.count(Notification.id))
                .where(Notification.user_id == user_id, Notification.is_read.is_(False))
            ) or 0
        )

    def get_owned(self, notification_id: uuid.UUID, user_id: uuid.UUID) -> Notification:
        return self._or_404(
            self.db.scalar(
                select(Notification).where(Notification.id == notification_id, Notification.user_id == user_id)
            )
        )

    def mark_all_read(self, user_id: uuid.UUID) -> int:
        result = self.db.execute(
            update(Notification).where(Notification.user_id == user_id, Notification.is_read.is_(False))
            .values(is_read=True)
        )
        return int(result.rowcount or 0)

    def recent_of_type(self, user_id: uuid.UUID, type_: str, since: datetime,
                       device_id: Optional[uuid.UUID] = None,
                       zone_id: Optional[uuid.UUID] = None) -> Optional[Notification]:
        stmt = select(Notification).where(
            Notification.user_id == user_id, Notification.type == type_, Notification.created_at >= since
        )
        if device_id:
            stmt = stmt.where(Notification.device_id == device_id)
        if zone_id:
            stmt = stmt.where(Notification.zone_id == zone_id)
        return self.db.scalar(stmt.limit(1))
