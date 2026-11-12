"""ET-based irrigation baseline (FAO-56 single crop coefficient scheduling).

    ETc      = Kc x ET0                      crop evapotranspiration for the coming day
    Dr_end   = Dr + ETc - Pe                 expected root-zone depletion at the end of the day
    need     = Dr_end   if Dr_end > RAW      refill to field capacity once the readily
             = 0        otherwise            available water (RAW = p x TAW) is used up

This is the scientific reference the ML models are compared against, the fallback when
no trained model is available, and the engine behind the 7-day water-demand projection.
The same vectorised implementation (``features.engineer_features``) is used for
training features, so baseline and models always see identical agronomy.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import pandas as pd

from ai_engine.data_processing import fao56
from ai_engine.data_processing.agronomy import get_crop, get_soil
from ai_engine.data_processing.features import RAW_FEATURES, engineer_features


@dataclass
class BaselineResult:
    need_mm: float
    etc_mm: Optional[float]
    kc: Optional[float]
    depletion_mm: Optional[float]
    raw_mm: Optional[float]
    taw_mm: Optional[float]
    effective_rain_mm: float
    usable: bool  # False when soil moisture or crop age is unknown


def _num(value) -> Optional[float]:
    return None if value is None or pd.isna(value) else float(value)


def baseline_from_engineered(row: pd.Series) -> BaselineResult:
    need = _num(row.get("baseline_need_mm"))
    return BaselineResult(
        need_mm=round(need, 2) if need is not None else 0.0,
        etc_mm=_num(row.get("etc_est_mm")),
        kc=_num(row.get("kc")),
        depletion_mm=_num(row.get("depletion_mm")),
        raw_mm=_num(row.get("raw_mm")),
        taw_mm=_num(row.get("taw_mm")),
        effective_rain_mm=_num(row.get("effective_forecast_rain_mm")) or 0.0,
        usable=need is not None,
    )


def baseline_need(raw_inputs: dict) -> BaselineResult:
    """FAO-56 baseline for one set of raw inputs (see features.RAW_FEATURES)."""
    frame = pd.DataFrame([{k: raw_inputs.get(k) for k in RAW_FEATURES}])
    return baseline_from_engineered(engineer_features(frame).iloc[0])


def project_water_demand(
    *,
    crop_name: str,
    soil_type: str,
    days_after_planting: int,
    soil_moisture_pct: Optional[float],
    daily_forecast: List[dict],
    latitude: Optional[float],
    area_m2: float,
    application_efficiency: float = 0.85,
    start_day_of_year: Optional[int] = None,
) -> List[dict]:
    """Project daily irrigation demand over the forecast horizon with the FAO-56 water balance.

    ``daily_forecast`` entries: {date, et0_mm?, tmax_c?, tmin_c?, precipitation_mm?,
    precipitation_probability_pct?}. ET0 falls back to Hargreaves when not supplied.
    Returns one entry per day: date, kc, etc_mm, effective_rain_mm, irrigation_mm, litres.
    """
    crop = get_crop(crop_name)
    soil = get_soil(soil_type)
    das = int(days_after_planting)
    zr = fao56.root_depth_m(crop, das)
    if soil_moisture_pct is None:
        depletion = 0.5 * fao56.readily_available_water_mm(soil, crop, zr)  # neutral assumption
    else:
        depletion = fao56.depletion_from_moisture_mm(soil_moisture_pct, soil, zr)

    out: List[dict] = []
    for offset, day in enumerate(daily_forecast):
        d = das + offset
        zr_d = fao56.root_depth_m(crop, d)
        taw = fao56.total_available_water_mm(soil, zr_d)
        raw = fao56.readily_available_water_mm(soil, crop, zr_d)
        kc = fao56.kc_for_day(crop, d)
        et0 = day.get("et0_mm")
        if et0 is None and day.get("tmax_c") is not None and day.get("tmin_c") is not None \
                and latitude is not None:
            doy = (start_day_of_year or 1) + offset
            et0 = fao56.et0_hargreaves(day["tmax_c"], day["tmin_c"], latitude, (doy - 1) % 365 + 1)
        if et0 is None:
            out.append({"date": day.get("date"), "kc": round(kc, 2), "etc_mm": None,
                        "effective_rain_mm": None, "irrigation_mm": None, "litres": None})
            continue
        etc = kc * et0
        rain_eff = fao56.effective_rainfall_mm(day.get("precipitation_mm") or 0.0,
                                               day.get("precipitation_probability_pct") or 100.0)
        dr_end = min(taw, max(0.0, depletion + etc - rain_eff))
        irrigation = dr_end if dr_end > raw else 0.0
        depletion = dr_end - irrigation
        out.append({
            "date": day.get("date"),
            "kc": round(kc, 2),
            "etc_mm": round(etc, 2),
            "effective_rain_mm": round(rain_eff, 2),
            "irrigation_mm": round(irrigation, 2),
            "litres": round(irrigation * area_m2 / max(0.1, application_efficiency), 1),
        })
    return out
