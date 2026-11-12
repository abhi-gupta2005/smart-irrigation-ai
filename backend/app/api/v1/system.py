"""/api/v1/system – runtime status (which integrations are live) and mock-mode controls."""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.db.session import get_db
from app.models import User
from app.mqtt import handlers
from app.mqtt.bus import get_bus
from app.repositories.device_repository import DeviceRepository
from app.security.deps import get_current_user
from app.services import crop_analysis_service, email_service, prediction_service
from app.services.errors import ServiceError
from app.simulator.manager import get_simulator

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/status", response_model=dict)
def system_status():
    """Public: tells the UI which mode the backend runs in (so mock mode is always labelled)."""
    settings = get_settings()
    water = prediction_service.predictor().status()
    crop = crop_analysis_service.identifier().status()
    return {
        "name": settings.app_name, "version": settings.app_version, "environment": settings.environment,
        "auth_provider": settings.auth_provider,
        "require_email_verification": settings.require_email_verification,
        "database": "sqlite (quick-start mode)" if settings.is_sqlite else "postgresql",
        "storage_provider": settings.storage_provider,
        "simulator_enabled": settings.simulator_enabled,
        "mqtt": {"enabled": settings.mqtt_enabled, "connected": get_bus().mqtt_connected,
                 "tls": settings.mqtt_tls, "messages": dict(handlers.stats)},
        "email_configured": email_service.smtp_configured(),
        "models": {
            "water_prediction": {"available": water["available"], "version": water["active_version"],
                                 "algorithm": water["algorithm"], "fallback": water["fallback"],
                                 "message": water["load_error"]},
            "crop_identification": {"available": crop["available"], "version": crop["active_version"],
                                    "message": crop["message"]},
            "crop_health": {"available": True},
        },
    }


class SimulatorInject(BaseModel):
    soil_moisture: Optional[float] = Field(default=None, ge=0, le=100)
    tank_level: Optional[float] = Field(default=None, ge=0, le=100)
    rain: Optional[bool] = None
    flow_blocked: Optional[bool] = None
    soil_sensor_fault: Optional[bool] = None


@router.post("/simulator/{device_id}/inject", response_model=dict)
def simulator_inject(device_id: uuid.UUID, body: SimulatorInject, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    """MOCK MODE ONLY: force a condition on a simulated device (dry soil, empty tank, rain, blocked
    flow, sensor fault) to demonstrate the alerts and safety interlocks."""
    if not get_settings().simulator_enabled:
        raise ServiceError("The simulator is disabled (SIMULATOR_ENABLED=false).", code="simulator_disabled")
    device = DeviceRepository(db).get_owned(device_id, user.id)
    sim = get_simulator().get(device.device_uid)
    if sim is None or not device.is_simulated:
        raise ServiceError("This is not a simulated device.", code="not_simulated")
    sim.inject(**body.model_dump())
    return {"device_uid": device.device_uid, "applied": body.model_dump(exclude_none=True)}
