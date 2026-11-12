"""Location-specific weather (current + forecast) from Open-Meteo (https://open-meteo.com).

Open-Meteo needs no API key. Results are cached per farm in ``weather_records`` for
WEATHER_CACHE_MINUTES; the stored snapshots double as the historical weather log.

INTEGRATION STATUS: the request/response handling follows the public Open-Meteo forecast
API and is unit-tested with a mocked HTTP transport. The sandbox this project was built in
had no route to api.open-meteo.com, so the live call must be confirmed on first run
(GET /api/v1/farms/{id}/weather?refresh=true). When the service cannot be reached the API
answers with the last stored snapshot marked ``stale`` – it never invents weather.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

import httpx
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.models import Farm, WeatherRecord, utcnow
from app.repositories.operations_repository import WeatherRepository
from app.services.errors import ServiceError, UnavailableError
from app.services.notification_service import notify

log = logging.getLogger(__name__)

CURRENT_VARS = "temperature_2m,relative_humidity_2m,precipitation,weather_code,wind_speed_10m"
HOURLY_VARS = ("temperature_2m,relative_humidity_2m,precipitation_probability,precipitation,"
               "wind_speed_10m,et0_fao_evapotranspiration")
DAILY_VARS = ("temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,"
              "et0_fao_evapotranspiration,shortwave_radiation_sum,wind_speed_10m_max")

WMO_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Rime fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Light showers",
    81: "Showers", 82: "Violent showers", 85: "Snow showers", 86: "Snow showers", 95: "Thunderstorm",
    96: "Thunderstorm with hail", 99: "Thunderstorm with hail",
}

_transport: Optional[httpx.BaseTransport] = None  # test hook


def set_transport(transport: Optional[httpx.BaseTransport]) -> None:
    global _transport
    _transport = transport


def describe_weather_code(code: Optional[int]) -> str:
    return WMO_CODES.get(code, "Unknown") if code is not None else "Unknown"


@dataclass
class ParsedWeather:
    timezone: Optional[str] = None
    elevation_m: Optional[float] = None
    temperature_c: Optional[float] = None
    humidity_pct: Optional[float] = None
    wind_speed_ms: Optional[float] = None
    precipitation_mm: Optional[float] = None
    weather_code: Optional[int] = None
    rain_probability_24h_pct: Optional[float] = None
    rain_forecast_24h_mm: Optional[float] = None
    et0_today_mm: Optional[float] = None
    daily: List[dict] = field(default_factory=list)
    hourly: List[dict] = field(default_factory=list)


def _col(block: dict, name: str, index: int):
    values = block.get(name) or []
    return values[index] if index < len(values) else None


def parse_open_meteo(raw: dict, now: Optional[datetime] = None) -> ParsedWeather:
    """Convert an Open-Meteo forecast response into the project's weather structure."""
    if not isinstance(raw, dict) or raw.get("error"):
        raise ServiceError(f"Weather service error: {raw.get('reason', 'invalid response')}"
                           if isinstance(raw, dict) else "Weather service returned an invalid response",
                           code="weather_error")
    now = now or utcnow()
    offset = timedelta(seconds=int(raw.get("utc_offset_seconds") or 0))
    local_today = (now + offset).date()
    out = ParsedWeather(timezone=raw.get("timezone"), elevation_m=raw.get("elevation"))

    current = raw.get("current") or {}
    out.temperature_c = current.get("temperature_2m")
    out.humidity_pct = current.get("relative_humidity_2m")
    out.wind_speed_ms = current.get("wind_speed_10m")
    out.precipitation_mm = current.get("precipitation")
    out.weather_code = current.get("weather_code")

    hourly = raw.get("hourly") or {}
    rain_24h, prob_24h, have_hourly = 0.0, 0.0, False
    daily_rh: dict[str, list[float]] = {}
    for i, stamp in enumerate(hourly.get("time") or []):
        try:
            local = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        ts_utc = (local - offset).replace(tzinfo=timezone.utc)
        rh = _col(hourly, "relative_humidity_2m", i)
        if rh is not None:
            daily_rh.setdefault(local.date().isoformat(), []).append(rh)
        if ts_utc < now - timedelta(hours=1) or ts_utc > now + timedelta(hours=48):
            continue
        entry = {
            "time": ts_utc.isoformat(),
            "local_hour": local.hour,
            "temperature_c": _col(hourly, "temperature_2m", i),
            "humidity_pct": rh,
            "precipitation_probability_pct": _col(hourly, "precipitation_probability", i),
            "precipitation_mm": _col(hourly, "precipitation", i),
            "wind_ms": _col(hourly, "wind_speed_10m", i),
            "et0_mm": _col(hourly, "et0_fao_evapotranspiration", i),
        }
        out.hourly.append(entry)
        if now <= ts_utc <= now + timedelta(hours=24):
            have_hourly = True
            rain_24h += entry["precipitation_mm"] or 0.0
            prob_24h = max(prob_24h, entry["precipitation_probability_pct"] or 0.0)

    daily = raw.get("daily") or {}
    for i, day in enumerate(daily.get("time") or []):
        try:
            d = date.fromisoformat(day)
        except ValueError:
            continue
        rh_values = daily_rh.get(day) or []
        entry = {
            "date": day,
            "is_past": d < local_today,
            "is_today": d == local_today,
            "tmax_c": _col(daily, "temperature_2m_max", i),
            "tmin_c": _col(daily, "temperature_2m_min", i),
            "precipitation_mm": _col(daily, "precipitation_sum", i),
            "precipitation_probability_pct": _col(daily, "precipitation_probability_max", i),
            "et0_mm": _col(daily, "et0_fao_evapotranspiration", i),
            "solar_mj": _col(daily, "shortwave_radiation_sum", i),
            "wind_max_ms": _col(daily, "wind_speed_10m_max", i),
            "rh_mean_pct": round(sum(rh_values) / len(rh_values), 1) if rh_values else None,
        }
        out.daily.append(entry)
        if entry["is_today"]:
            out.et0_today_mm = entry["et0_mm"]

    if have_hourly:
        out.rain_forecast_24h_mm = round(rain_24h, 2)
        out.rain_probability_24h_pct = prob_24h
    else:  # fall back to today's daily values
        today = next((d for d in out.daily if d["is_today"]), None)
        if today:
            out.rain_forecast_24h_mm = today["precipitation_mm"]
            out.rain_probability_24h_pct = today["precipitation_probability_pct"]
    return out


def fetch_open_meteo(latitude: float, longitude: float) -> dict:
    settings = get_settings()
    params = {
        "latitude": round(latitude, 4), "longitude": round(longitude, 4), "current": CURRENT_VARS,
        "hourly": HOURLY_VARS, "daily": DAILY_VARS, "timezone": "auto", "forecast_days": 7,
        "past_days": 3, "wind_speed_unit": "ms",
    }
    try:
        with httpx.Client(timeout=settings.weather_timeout_s, transport=_transport) as client:
            response = client.get(settings.weather_base_url, params=params)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Weather request failed: %s: %s", exc.__class__.__name__, exc)
        raise UnavailableError("Weather service unreachable – no forecast could be downloaded",
                               code="weather_unavailable") from exc


def get_weather(db: Session, farm: Farm, force_refresh: bool = False) -> tuple[Optional[WeatherRecord], bool, Optional[str]]:
    """Return (record, stale, error). ``record`` is None only if nothing was ever fetched."""
    settings = get_settings()
    repo = WeatherRepository(db)
    latest = repo.latest_for_farm(farm.id)
    if farm.latitude is None or farm.longitude is None:
        return latest, latest is not None, "Farm location is not set. Add coordinates to enable weather."
    fresh_enough = latest is not None and (
        utcnow() - latest.fetched_at < timedelta(minutes=settings.weather_cache_minutes)
    )
    if fresh_enough and not force_refresh:
        return latest, False, None
    try:
        parsed = parse_open_meteo(fetch_open_meteo(farm.latitude, farm.longitude))
    except ServiceError as exc:
        log.warning("Weather refresh failed for farm %s: %s", farm.id, exc.detail)
        return latest, latest is not None, exc.detail
    record = WeatherRecord(
        farm_id=farm.id, source="open-meteo", temperature_c=parsed.temperature_c,
        humidity_pct=parsed.humidity_pct, wind_speed_ms=parsed.wind_speed_ms,
        precipitation_mm=parsed.precipitation_mm, weather_code=parsed.weather_code,
        rain_probability_24h_pct=parsed.rain_probability_24h_pct,
        rain_forecast_24h_mm=parsed.rain_forecast_24h_mm, et0_today_mm=parsed.et0_today_mm,
        daily=parsed.daily, hourly=parsed.hourly,
    )
    db.add(record)
    if parsed.timezone and farm.timezone != parsed.timezone:
        farm.timezone = parsed.timezone
    if parsed.elevation_m is not None and farm.elevation_m is None:
        farm.elevation_m = parsed.elevation_m
    db.flush()
    if (parsed.rain_probability_24h_pct or 0) >= 60 and (parsed.rain_forecast_24h_mm or 0) >= 3:
        notify(db, user_id=farm.owner_id, type="rain_forecast", severity="info", farm_id=farm.id,
               title=f"Rain forecast for {farm.name}",
               message=f"{parsed.rain_forecast_24h_mm:.1f} mm expected in the next 24 h "
                       f"(probability {parsed.rain_probability_24h_pct:.0f} %). Automatic irrigation "
                       "will be deferred where configured.",
               cooldown_minutes=720)
    return record, False, None
