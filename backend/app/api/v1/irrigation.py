"""/api/v1/irrigation – manual control, schedules, AI-assisted mode, emergency stop, history."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.presenters import device_out, schedule_out
from app.db.session import get_db
from app.models import Farm, Field, IrrigationSchedule, User, Zone, utcnow
from app.repositories.device_repository import CommandRepository, DeviceRepository, SensorRepository
from app.repositories.farm_repository import ZoneRepository
from app.repositories.operations_repository import (
    IrrigationRepository, PredictionRepository, ScheduleRepository,
)
from app.schemas.device import CommandOut, SensorReadingOut
from app.schemas.operations import (
    AiCycleResponse, DecisionOut, EventOut, ModeRequest, PredictionOut, ScheduleCreate, ScheduleOut,
    ScheduleUpdate, StartRequest, StartResponse, ZoneStateOut,
)
from app.security.deps import get_current_user
from app.services import analytics_service, command_service, irrigation_service
from app.services.decision_engine import IrrigationRequest
from app.services.errors import NotFoundError, ServiceError

router = APIRouter(prefix="/irrigation", tags=["irrigation"])


def _zone(db: Session, zone_id: uuid.UUID, user: User) -> Zone:
    return ZoneRepository(db).get_owned(zone_id, user.id)


@router.get("/zones/{zone_id}/state", response_model=ZoneStateOut)
def zone_state(zone_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Everything the control panel shows for one zone."""
    zone = _zone(db, zone_id, user)
    now = utcnow()
    field = db.get(Field, zone.field_id)
    farm = db.get(Farm, field.farm_id)
    device = DeviceRepository(db).for_zone(zone.id)
    reading = SensorRepository(db).latest_for_zone(zone.id)
    events = IrrigationRepository(db)
    active = events.active_for_zone(zone.id)
    recent = events.events([zone.id], limit=1)
    prediction = PredictionRepository(db).latest_for_zone(zone.id)
    limits = command_service.device_config_for_zone(zone)
    limits.update(max_daily_litres=zone.max_daily_litres, flow_rate_lpm=zone.flow_rate_lpm,
                  rain_defer_probability_pct=zone.rain_defer_probability_pct, rain_defer_mm=zone.rain_defer_mm)
    return ZoneStateOut(
        zone_id=zone.id, zone_name=zone.name, irrigation_mode=zone.irrigation_mode,
        device=device_out(db, device).model_dump(mode="json") if device else None,
        reading=SensorReadingOut.model_validate(reading).model_dump(mode="json") if reading else None,
        reading_age_s=(now - reading.recorded_at).total_seconds() if reading else None,
        active_event=EventOut.model_validate(active) if active else None,
        last_event=EventOut.model_validate(recent[0]) if recent else None,
        litres_today=round(events.litres_since(zone.id, irrigation_service.local_day_start(farm, now)), 1),
        max_daily_litres=zone.max_daily_litres, limits=limits,
        latest_prediction=PredictionOut.model_validate(prediction) if prediction else None,
        is_simulated=bool((device and device.is_simulated) or (reading and reading.is_simulated)),
    )


@router.put("/zones/{zone_id}/mode", response_model=dict)
def set_mode(zone_id: uuid.UUID, body: ModeRequest, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    zone = _zone(db, zone_id, user)
    zone.irrigation_mode = body.mode
    db.commit()
    return {"zone_id": str(zone.id), "irrigation_mode": zone.irrigation_mode}


@router.post("/zones/{zone_id}/start", response_model=StartResponse, status_code=status.HTTP_202_ACCEPTED)
def start(zone_id: uuid.UUID, body: StartRequest, user: User = Depends(get_current_user),
          db: Session = Depends(get_db)):
    """Manual start. The request passes through the same safety validation as automatic runs;
    a blocked request returns HTTP 409 with the failed checks."""
    zone = _zone(db, zone_id, user)
    outcome = irrigation_service.start_irrigation(
        db, zone, IrrigationRequest(trigger="manual", duration_s=body.duration_s, litres=body.litres),
        user_id=user.id)
    return StartResponse(decision=DecisionOut(**outcome["decision"].to_dict()),
                         event=EventOut.model_validate(outcome["event"]),
                         command=CommandOut.model_validate(outcome["command"]))


@router.post("/zones/{zone_id}/stop", response_model=CommandOut, status_code=status.HTTP_202_ACCEPTED)
def stop(zone_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Manual override: stop the pump now (always allowed)."""
    return irrigation_service.stop_irrigation(db, _zone(db, zone_id, user), user.id)


@router.post("/zones/{zone_id}/emergency-stop", response_model=dict, status_code=status.HTTP_202_ACCEPTED)
def emergency_stop(zone_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    zone = _zone(db, zone_id, user)
    device = DeviceRepository(db).for_zone(zone.id)
    if device is None:
        raise ServiceError("No ESP32 controller is assigned to this zone.", code="no_device")
    command = irrigation_service.emergency_stop(db, device, user.id)
    return {"device_id": str(device.id), "command_id": str(command.id), "command_status": command.status,
            "estop_active": True}


@router.post("/zones/{zone_id}/clear-emergency-stop", response_model=dict, status_code=status.HTTP_202_ACCEPTED)
def clear_emergency_stop(zone_id: uuid.UUID, user: User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    zone = _zone(db, zone_id, user)
    device = DeviceRepository(db).for_zone(zone.id)
    if device is None:
        raise ServiceError("No ESP32 controller is assigned to this zone.", code="no_device")
    command = irrigation_service.clear_emergency_stop(db, device, user.id)
    db.refresh(device)
    return {"device_id": str(device.id), "command_id": str(command.id) if command else None,
            "estop_active": device.estop_active,
            "note": None if command else "Controller unreachable: the cloud lock was released. If the "
                                         "controller is still latched it will report it on reconnect."}


@router.post("/emergency-stop-all", response_model=dict, status_code=status.HTTP_202_ACCEPTED)
def emergency_stop_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Latch the emergency stop on every controller of the account."""
    devices = DeviceRepository(db).list_for_owner(user.id)
    for device in devices:
        irrigation_service.emergency_stop(db, device, user.id)
    return {"devices": len(devices)}


@router.post("/zones/{zone_id}/evaluate", response_model=AiCycleResponse)
def evaluate_ai(zone_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Dry run of the AI-assisted cycle: prediction + decision, nothing is sent to the device."""
    zone = _zone(db, zone_id, user)
    outcome = irrigation_service.run_ai_cycle(db, zone, user.id, execute=False)
    return _cycle_response(outcome, executed=False)


@router.post("/zones/{zone_id}/run-ai", response_model=AiCycleResponse, status_code=status.HTTP_202_ACCEPTED)
def run_ai(zone_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Run one AI-assisted cycle now and execute it if the safety engine approves."""
    zone = _zone(db, zone_id, user)
    outcome = irrigation_service.run_ai_cycle(db, zone, user.id, execute=True)
    return _cycle_response(outcome, executed=True)


def _cycle_response(outcome: dict, executed: bool) -> AiCycleResponse:
    decision = outcome.get("decision")
    return AiCycleResponse(
        decision=DecisionOut(**decision.to_dict()) if decision else None,
        prediction=PredictionOut.model_validate(outcome["prediction"]) if outcome.get("prediction") else None,
        event=EventOut.model_validate(outcome["event"]) if outcome.get("event") else None,
        error=outcome.get("error"), executed=executed,
    )


@router.get("/events", response_model=List[EventOut])
def list_events(zone_id: Optional[uuid.UUID] = Query(None), farm_id: Optional[uuid.UUID] = Query(None),
                start: Optional[datetime] = Query(None), end: Optional[datetime] = Query(None),
                limit: int = Query(100, ge=1, le=1000), user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    zones = analytics_service.resolve_zones(db, user, farm_id, zone_id)
    return IrrigationRepository(db).events([z.id for z in zones], start, end, limit)


@router.get("/commands/{command_id}", response_model=CommandOut)
def get_command(command_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Command status for acknowledgement tracking (pending → sent → accepted → completed)."""
    command = CommandRepository(db).get(command_id)
    if command is None:
        raise NotFoundError("Command not found")
    DeviceRepository(db).get_owned(command.device_id, user.id)  # ownership check
    return command


# ---------------------------------------------------------------------- schedules
def _minutes(hhmm: str) -> int:
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)


@router.get("/schedules", response_model=List[ScheduleOut])
def list_schedules(zone_id: Optional[uuid.UUID] = Query(None), user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    zones = analytics_service.resolve_zones(db, user, None, zone_id)
    return [schedule_out(s) for s in ScheduleRepository(db).for_zones([z.id for z in zones])]


@router.post("/schedules", response_model=ScheduleOut, status_code=status.HTTP_201_CREATED)
def create_schedule(body: ScheduleCreate, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    zone = _zone(db, body.zone_id, user)
    if body.duration_s > zone.max_duration_s:
        raise ServiceError(f"Duration exceeds the zone's maximum of {zone.max_duration_s} s",
                           code="duration_too_long")
    schedule = ScheduleRepository(db).add(IrrigationSchedule(
        zone_id=zone.id, name=body.name, days_of_week=body.days_of_week,
        start_minute=_minutes(body.start_time), duration_s=body.duration_s, enabled=body.enabled))
    db.commit()
    return schedule_out(schedule)


def _owned_schedule(db: Session, schedule_id: uuid.UUID, user: User) -> IrrigationSchedule:
    schedule = ScheduleRepository(db).get(schedule_id)
    if schedule is None:
        raise NotFoundError("Schedule not found")
    _zone(db, schedule.zone_id, user)
    return schedule


@router.patch("/schedules/{schedule_id}", response_model=ScheduleOut)
def update_schedule(schedule_id: uuid.UUID, body: ScheduleUpdate, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    schedule = _owned_schedule(db, schedule_id, user)
    zone = db.get(Zone, schedule.zone_id)
    if body.name is not None:
        schedule.name = body.name
    if body.days_of_week is not None:
        if any(d < 0 or d > 6 for d in body.days_of_week):
            raise ServiceError("days_of_week values must be between 0 and 6", code="invalid_days")
        schedule.days_of_week = sorted(set(body.days_of_week))
    if body.start_time is not None:
        schedule.start_minute = _minutes(body.start_time)
        schedule.last_run_at = None
    if body.duration_s is not None:
        if body.duration_s > zone.max_duration_s:
            raise ServiceError(f"Duration exceeds the zone's maximum of {zone.max_duration_s} s",
                               code="duration_too_long")
        schedule.duration_s = body.duration_s
    if body.enabled is not None:
        schedule.enabled = body.enabled
    db.commit()
    return schedule_out(schedule)


@router.delete("/schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule(schedule_id: uuid.UUID, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    ScheduleRepository(db).delete(_owned_schedule(db, schedule_id, user))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
