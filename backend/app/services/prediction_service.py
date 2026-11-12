"""ML water prediction for a zone: gather inputs -> run the AI engine -> log the prediction."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.data_processing import fao56
from ai_engine.data_processing.agronomy import CROPS, get_crop
from ai_engine.inference.water_inference import WaterInputs, WaterPrediction, get_predictor
from ai_engine.water_prediction.et_baseline import project_water_demand
from ai_engine.water_prediction.window import is_urgent, recommend_window
from app.config.settings import get_settings
from app.models import CropRecord, Farm, Field, IrrigationEvent, MLPrediction, WeatherRecord, Zone, utcnow
from app.repositories.device_repository import SensorRepository
from app.repositories.farm_repository import CropRecordRepository
from app.repositories.operations_repository import IrrigationRepository
from app.services import weather_service
from app.services.errors import ServiceError
from app.services.notification_service import notify

log = logging.getLogger(__name__)

READING_MAX_AGE = timedelta(hours=6)
WIND_10M_TO_2M = 0.748  # FAO-56 eq. 47 for a 10 m anemometer


def predictor():
    return get_predictor(get_settings().model_dir)


def farm_tz(farm: Optional[Farm]) -> ZoneInfo:
    try:
        return ZoneInfo(farm.timezone if farm and farm.timezone else "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def resolve_crop_record(db: Session, zone: Zone) -> Optional[CropRecord]:
    if zone.crop_record_id:
        record = db.get(CropRecord, zone.crop_record_id)
        if record is not None:
            return record
    return CropRecordRepository(db).active_for_field(zone.field_id)


def crop_age(record: CropRecord, today: date) -> tuple[int, str, str]:
    """(days after planting used for Kc, growth stage, source 'auto' | 'manual')."""
    days = max(0, (today - record.planting_date).days)
    crop = CROPS.get(record.crop.name.lower())
    if crop is None:
        return days, record.growth_stage or "initial", "manual" if record.growth_stage else "auto"
    if record.growth_stage:
        return fao56.representative_day(crop, record.growth_stage), record.growth_stage, "manual"
    return days, fao56.growth_stage(crop, days), "auto"


def build_inputs(db: Session, zone: Zone) -> tuple[WaterInputs, dict]:
    """Collect every model input for a zone. Raises ServiceError when no crop is assigned."""
    field = db.get(Field, zone.field_id)
    farm = db.get(Farm, field.farm_id)
    record = resolve_crop_record(db, zone)
    if record is None:
        raise ServiceError("No crop is recorded for this field. Add a crop record (crop + planting date) "
                           "to enable water prediction.", code="no_crop")
    now = utcnow()
    tz = farm_tz(farm)
    today = now.astimezone(tz).date()
    das, stage, stage_source = crop_age(record, today)

    reading = SensorRepository(db).latest_for_zone(zone.id)
    fresh = reading is not None and now - reading.recorded_at <= READING_MAX_AGE
    moisture = reading.soil_moisture_pct if fresh else None
    temperature = reading.temperature_c if fresh else None
    humidity = reading.humidity_pct if fresh else None

    weather, stale, weather_error = weather_service.get_weather(db, farm)
    tmax = tmin = solar = wind = rain_24 = rain_72 = fc_rain = fc_prob = fc_et0 = None
    daily, hourly = [], []
    if weather is not None and now - weather.fetched_at <= timedelta(hours=12):
        daily, hourly = weather.daily or [], weather.hourly or []
        today_entry = next((d for d in daily if d.get("is_today")), None)
        if today_entry:
            tmax, tmin = today_entry.get("tmax_c"), today_entry.get("tmin_c")
            solar = today_entry.get("solar_mj")
        winds = [h["wind_ms"] for h in hourly if h.get("wind_ms") is not None][:24]
        if winds:
            wind = sum(winds) / len(winds) * WIND_10M_TO_2M
        elif weather.wind_speed_ms is not None:
            wind = weather.wind_speed_ms * WIND_10M_TO_2M
        past = [d for d in daily if d.get("is_past") and d.get("precipitation_mm") is not None]
        if past:
            rain_24 = past[-1]["precipitation_mm"]
            rain_72 = sum(d["precipitation_mm"] for d in past[-3:])
        fc_rain, fc_prob, fc_et0 = (weather.rain_forecast_24h_mm, weather.rain_probability_24h_pct,
                                    weather.et0_today_mm)
        temperature = temperature if temperature is not None else weather.temperature_c
        humidity = humidity if humidity is not None else weather.humidity_pct

    repo = IrrigationRepository(db)
    last = repo.last_completed(zone.id)
    if last is not None and last.ended_at is not None:
        days_since = min(30.0, (now - last.ended_at).total_seconds() / 86400.0)
        last_mm = (last.actual_litres or 0.0) / zone.area_m2
    else:
        days_since, last_mm = 30.0, 0.0
    applied_7d = db.scalar(
        select(func.coalesce(func.sum(IrrigationEvent.actual_litres), 0.0)).where(
            IrrigationEvent.zone_id == zone.id, IrrigationEvent.requested_at >= now - timedelta(days=7))
    ) or 0.0

    inputs = WaterInputs(
        soil_type=field.soil_type, crop=record.crop.name.lower(), area_m2=zone.area_m2,
        soil_moisture_pct=moisture, days_after_planting=das, temperature_c=temperature, tmax_c=tmax,
        tmin_c=tmin, humidity_pct=humidity, wind_ms=wind, solar_mj=solar, rain_last_24h_mm=rain_24,
        rain_last_72h_mm=rain_72, forecast_rain_24h_mm=fc_rain, forecast_rain_prob_pct=fc_prob,
        forecast_et0_mm=fc_et0, latitude=farm.latitude, day_of_year=today.timetuple().tm_yday,
        days_since_irrigation=days_since, last_irrigation_mm=last_mm,
        water_applied_7d_mm=float(applied_7d) / zone.area_m2,
        application_efficiency=zone.application_efficiency, flow_rate_lpm=zone.flow_rate_lpm,
    )
    context = {
        "now": now, "tz": tz, "today": today, "farm": farm, "field": field, "record": record,
        "growth_stage": stage, "stage_source": stage_source, "daily": daily, "hourly": hourly,
        "reading_at": reading.recorded_at if reading else None, "reading_fresh": fresh,
        "reading_simulated": bool(reading.is_simulated) if reading else False,
        "weather_at": weather.fetched_at if weather else None, "weather_stale": stale,
        "weather_error": weather_error,
    }
    return inputs, context


def predict_for_zone(db: Session, zone: Zone, owner_id, announce: bool = False) -> MLPrediction:
    """Run and log a prediction for a zone."""
    inputs, ctx = build_inputs(db, zone)
    result: WaterPrediction = predictor().predict(inputs)

    window = {"start": None, "end": None, "reason": None}
    if result.irrigation_required:
        offset = ctx["now"].astimezone(ctx["tz"]).utcoffset() or timedelta(0)
        window = recommend_window(
            ctx["hourly"], ctx["now"], result.duration_s,
            urgent=is_urgent(result.agronomy.get("depletion_mm"), result.agronomy.get("taw_mm")),
            utc_offset_hours=offset.total_seconds() / 3600.0,
        )

    forecast = []
    upcoming = [d for d in ctx["daily"] if not d.get("is_past")][:7]
    if upcoming and inputs.crop in CROPS and inputs.days_after_planting is not None:
        forecast = project_water_demand(
            crop_name=inputs.crop, soil_type=inputs.soil_type, days_after_planting=inputs.days_after_planting,
            soil_moisture_pct=inputs.soil_moisture_pct, daily_forecast=upcoming, latitude=inputs.latitude,
            area_m2=zone.area_m2, application_efficiency=zone.application_efficiency,
            start_day_of_year=inputs.day_of_year,
        )

    data_quality = dict(result.data_quality)
    data_quality.update({
        "source": result.source,
        "probability_required": result.probability_required,
        "confidence_notes": result.confidence_notes,
        "agronomy": result.agronomy,
        "crop": get_crop(inputs.crop).name if inputs.crop in CROPS else inputs.crop,
        "growth_stage": ctx["growth_stage"], "growth_stage_source": ctx["stage_source"],
        "sensor_reading_at": ctx["reading_at"].isoformat() if ctx["reading_at"] else None,
        "sensor_reading_fresh": ctx["reading_fresh"],
        "uses_simulated_sensor_data": ctx["reading_simulated"],
        "weather_fetched_at": ctx["weather_at"].isoformat() if ctx["weather_at"] else None,
        "weather_stale": ctx["weather_stale"], "weather_error": ctx["weather_error"],
        "window_reason": window["reason"],
        "forecast_method": "FAO-56 water-balance projection" if forecast else None,
    })
    features = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in inputs.raw_features().items()}
    features.update(area_m2=zone.area_m2, application_efficiency=zone.application_efficiency,
                    flow_rate_lpm=zone.flow_rate_lpm)

    prediction = MLPrediction(
        zone_id=zone.id, owner_id=owner_id, model_name=result.model_name, model_version=result.model_version,
        features=features, irrigation_required=result.irrigation_required, water_mm=result.water_mm,
        water_litres=result.water_litres, duration_s=min(result.duration_s, 2_000_000_000),
        interval_low_litres=result.interval_low_litres, interval_high_litres=result.interval_high_litres,
        confidence=result.confidence, baseline_litres=result.baseline_litres,
        window_start=window["start"], window_end=window["end"], explanation=result.explanation,
        forecast=forecast, data_quality=data_quality,
    )
    db.add(prediction)
    db.flush()
    if announce and result.irrigation_required:
        notify(db, user_id=owner_id, type="prediction_available", severity="info", zone_id=zone.id,
               title=f"Irrigation recommended for zone '{zone.name}'",
               message=f"Estimated requirement {result.water_litres:.0f} L "
                       f"({result.water_mm:.1f} mm), confidence {result.confidence}.",
               data={"prediction_id": str(prediction.id)}, cooldown_minutes=360)
    return prediction
