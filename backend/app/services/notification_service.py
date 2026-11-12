"""In-app notifications and optional e-mail alerts."""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Farm, Field, Notification, User, UserSettings, Zone, utcnow
from app.models.enums import NOTIFICATION_TYPES
from app.repositories.operations_repository import NotificationRepository
from app.services import email_service

log = logging.getLogger(__name__)

# Types e-mailed by default once the user switches e-mail notifications on.
DEFAULT_EMAIL_TYPES = frozenset(
    {"tank_empty", "pump_malfunction", "device_offline", "sensor_failure", "emergency_stop", "abnormal_flow"}
)

TYPE_LABELS = {
    "low_soil_moisture": "Low soil moisture",
    "high_temperature": "High temperature",
    "rain_forecast": "Rainfall forecast",
    "tank_empty": "Tank empty / low",
    "abnormal_flow": "Abnormal water flow",
    "pump_malfunction": "Pump malfunction",
    "device_offline": "Device offline",
    "device_online": "Device back online",
    "sensor_failure": "Sensor failure",
    "irrigation_started": "Irrigation started",
    "irrigation_completed": "Irrigation completed",
    "irrigation_blocked": "Irrigation blocked or deferred",
    "crop_health_warning": "Crop image health warning",
    "prediction_available": "ML prediction available",
    "emergency_stop": "Emergency stop",
    "system": "System messages",
}


def effective_prefs(settings: Optional[UserSettings]) -> dict:
    """Per-type preferences with defaults filled in."""
    stored = (settings.notification_prefs if settings else None) or {}
    prefs = {}
    for type_ in NOTIFICATION_TYPES:
        entry = stored.get(type_) or {}
        prefs[type_] = {
            "label": TYPE_LABELS.get(type_, type_),
            "in_app": bool(entry.get("in_app", True)),
            "email": bool(entry.get("email", type_ in DEFAULT_EMAIL_TYPES)),
        }
    return prefs


def zone_context(db: Session, zone_id: Optional[uuid.UUID]) -> tuple[Optional[Zone], Optional[Field], Optional[Farm]]:
    if zone_id is None:
        return None, None, None
    zone = db.get(Zone, zone_id)
    if zone is None:
        return None, None, None
    field = db.get(Field, zone.field_id)
    farm = db.get(Farm, field.farm_id) if field else None
    return zone, field, farm


def notify(
    db: Session,
    *,
    user_id: uuid.UUID,
    type: str,
    title: str,
    message: str = "",
    severity: str = "info",
    farm_id: Optional[uuid.UUID] = None,
    zone_id: Optional[uuid.UUID] = None,
    device_id: Optional[uuid.UUID] = None,
    data: Optional[dict] = None,
    cooldown_minutes: int = 0,
) -> Optional[Notification]:
    """Create a notification (respecting user preferences and a per-type cool-down)."""
    if type not in NOTIFICATION_TYPES:
        raise ValueError(f"Unknown notification type '{type}'")
    repo = NotificationRepository(db)
    if cooldown_minutes > 0:
        since = utcnow() - timedelta(minutes=cooldown_minutes)
        if repo.recent_of_type(user_id, type, since, device_id=device_id, zone_id=zone_id) is not None:
            return None
    settings = db.scalar(select(UserSettings).where(UserSettings.user_id == user_id))
    prefs = effective_prefs(settings)[type]
    wants_email = bool(settings and settings.email_notifications and prefs["email"])
    if not prefs["in_app"] and not wants_email:
        return None
    if farm_id is None and zone_id is not None:
        _, _, farm = zone_context(db, zone_id)
        farm_id = farm.id if farm else None
    notification = Notification(
        user_id=user_id, farm_id=farm_id, zone_id=zone_id, device_id=device_id, type=type,
        severity=severity, title=title[:200], message=message, data=data or {},
        is_read=not prefs["in_app"],
    )
    db.add(notification)
    db.flush()
    if wants_email:
        user = db.get(User, user_id)
        if user is not None and email_service.send_email(
            user.email, f"[Smart Irrigation] {title}", f"{message}\n\nSeverity: {severity}"
        ):
            notification.emailed_at = utcnow()
    return notification
