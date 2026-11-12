"""/api/v1/farms – farm management, location and weather."""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import List
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.presenters import farm_detail, farm_out
from app.db.session import get_db
from app.models import Farm, User, utcnow
from app.repositories.farm_repository import FarmRepository
from app.repositories.operations_repository import WeatherRepository
from app.schemas.farm import FarmCreate, FarmDetail, FarmOut, FarmUpdate, WeatherOut
from app.security.deps import get_current_user
from app.services import weather_service
from app.services.errors import ServiceError

router = APIRouter(prefix="/farms", tags=["farms"])


def _validate_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ServiceError(f"Unknown timezone '{name}'", code="invalid_timezone") from exc
    return name


@router.get("", response_model=List[FarmOut])
def list_farms(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [farm_out(db, f) for f in FarmRepository(db).list_for_owner(user.id)]


@router.post("", response_model=FarmOut, status_code=status.HTTP_201_CREATED)
def create_farm(body: FarmCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = body.model_dump()
    data["timezone"] = _validate_timezone(data["timezone"])
    farm = FarmRepository(db).add(Farm(owner_id=user.id, **data))
    db.commit()
    return farm_out(db, farm)


@router.get("/{farm_id}", response_model=FarmDetail)
def get_farm(farm_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return farm_detail(db, FarmRepository(db).get_owned(farm_id, user.id))


@router.patch("/{farm_id}", response_model=FarmOut)
def update_farm(farm_id: uuid.UUID, body: FarmUpdate, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    farm = FarmRepository(db).get_owned(farm_id, user.id)
    changes = body.model_dump(exclude_unset=True)
    if "timezone" in changes and changes["timezone"]:
        _validate_timezone(changes["timezone"])
    for key, value in changes.items():
        if key in ("name", "timezone") and value is None:
            continue
        setattr(farm, key, value)
    if (farm.latitude is None) != (farm.longitude is None):
        raise ServiceError("Provide both latitude and longitude, or neither", code="invalid_location")
    db.commit()
    return farm_out(db, farm)


@router.delete("/{farm_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_farm(farm_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = FarmRepository(db)
    repo.delete(repo.get_owned(farm_id, user.id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{farm_id}/weather", response_model=WeatherOut)
def farm_weather(farm_id: uuid.UUID, refresh: bool = Query(False, description="Bypass the cache"),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Current weather and 7-day forecast for the farm location (cached; marked stale on failure)."""
    farm = FarmRepository(db).get_owned(farm_id, user.id)
    record, stale, error = weather_service.get_weather(db, farm, force_refresh=refresh)
    db.commit()
    if record is None:
        return WeatherOut(available=False, farm_id=farm.id, error=error or "No weather data available yet.")
    return WeatherOut(
        available=True, farm_id=farm.id, stale=stale, error=error, source=record.source,
        fetched_at=record.fetched_at, temperature_c=record.temperature_c, humidity_pct=record.humidity_pct,
        wind_speed_ms=record.wind_speed_ms, precipitation_mm=record.precipitation_mm,
        weather_code=record.weather_code,
        description=weather_service.describe_weather_code(record.weather_code),
        rain_probability_24h_pct=record.rain_probability_24h_pct,
        rain_forecast_24h_mm=record.rain_forecast_24h_mm, et0_today_mm=record.et0_today_mm,
        daily=record.daily or [], hourly=record.hourly or [],
    )


@router.get("/{farm_id}/weather/history", response_model=List[dict])
def farm_weather_history(farm_id: uuid.UUID, days: int = Query(14, ge=1, le=365),
                         user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Stored weather snapshots (the historical record builds up as the system runs)."""
    farm = FarmRepository(db).get_owned(farm_id, user.id)
    rows = WeatherRepository(db).history(farm.id, utcnow() - timedelta(days=days))
    return [{"fetched_at": r.fetched_at, "temperature_c": r.temperature_c, "humidity_pct": r.humidity_pct,
             "wind_speed_ms": r.wind_speed_ms, "precipitation_mm": r.precipitation_mm,
             "rain_forecast_24h_mm": r.rain_forecast_24h_mm, "et0_today_mm": r.et0_today_mm,
             "source": r.source} for r in rows]
