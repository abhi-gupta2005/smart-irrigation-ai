"""Feature engineering for the water-requirement models.

Raw inputs (what the backend can actually measure or look up) are turned into
agronomically meaningful features using FAO-56 relationships. The same function is used
for training and inference, so there is no train/serve skew.

Raw inputs
----------
soil_moisture_pct, soil_type, crop, days_after_planting, temperature_c, tmax_c, tmin_c,
humidity_pct, wind_ms, solar_mj, rain_last_24h_mm, rain_last_72h_mm, forecast_rain_24h_mm,
forecast_rain_prob_pct, forecast_et0_mm, latitude, day_of_year, days_since_irrigation,
last_irrigation_mm, water_applied_7d_mm

Field area is deliberately NOT a model feature: the models predict a water *depth* (mm),
which is converted to litres with  litres = mm x area_m2 / application_efficiency.

Missing values are allowed everywhere (NaN). Engineered features propagate NaN and the
model pipeline imputes them with training medians; ``n_missing`` tells the model (and the
confidence estimate) how much of the input was actually observed.
"""
from __future__ import annotations

from typing import Dict, List

import numpy as np
import pandas as pd

from .agronomy import CROPS, SOILS

RAW_NUMERIC: List[str] = [
    "soil_moisture_pct", "days_after_planting", "temperature_c", "tmax_c", "tmin_c", "humidity_pct",
    "wind_ms", "solar_mj", "rain_last_24h_mm", "rain_last_72h_mm", "forecast_rain_24h_mm",
    "forecast_rain_prob_pct", "forecast_et0_mm", "latitude", "day_of_year", "days_since_irrigation",
    "last_irrigation_mm", "water_applied_7d_mm",
]
RAW_CATEGORICAL: List[str] = ["soil_type", "crop"]
RAW_FEATURES: List[str] = RAW_NUMERIC + RAW_CATEGORICAL
TARGET = "irrigation_need_mm"
GROUP = "season_id"

ENGINEERED_NUMERIC: List[str] = [
    "growth_stage_idx", "kc", "root_depth_m", "fc_pct", "wp_pct", "taw_mm", "raw_mm", "depletion_mm",
    "depletion_frac", "depletion_excess_mm", "et0_hargreaves_mm", "etc_est_mm", "vpd_kpa",
    "effective_forecast_rain_mm", "baseline_need_mm", "doy_sin", "doy_cos", "n_missing",
]
MODEL_NUMERIC: List[str] = RAW_NUMERIC + ENGINEERED_NUMERIC
MODEL_CATEGORICAL: List[str] = RAW_CATEGORICAL
MODEL_FEATURES: List[str] = MODEL_NUMERIC + MODEL_CATEGORICAL

# Inputs whose absence should lower the confidence of a prediction.
KEY_INPUTS: List[str] = [
    "soil_moisture_pct", "days_after_planting", "temperature_c", "humidity_pct",
    "forecast_rain_24h_mm", "forecast_et0_mm",
]

FEATURE_LABELS: Dict[str, str] = {
    "soil_moisture_pct": "Soil moisture",
    "days_after_planting": "Crop age / growth stage",
    "temperature_c": "Air temperature",
    "humidity_pct": "Relative humidity",
    "wind_ms": "Wind speed",
    "solar_mj": "Solar radiation",
    "rain_last_24h_mm": "Rain in the last 24 h",
    "rain_last_72h_mm": "Rain in the last 3 days",
    "forecast_rain_24h_mm": "Forecast rain (next 24 h)",
    "forecast_et0_mm": "Forecast evapotranspiration",
    "days_since_irrigation": "Days since last irrigation",
    "water_applied_7d_mm": "Water applied in the last 7 days",
    "soil_type": "Soil type",
    "crop": "Crop type",
}

# Raw inputs perturbed together when explaining a prediction.
EXPLANATION_GROUPS: Dict[str, List[str]] = {
    "soil_moisture_pct": ["soil_moisture_pct"],
    "days_after_planting": ["days_after_planting"],
    "temperature_c": ["temperature_c", "tmax_c", "tmin_c"],
    "humidity_pct": ["humidity_pct"],
    "wind_ms": ["wind_ms"],
    "solar_mj": ["solar_mj"],
    "rain_last_72h_mm": ["rain_last_24h_mm", "rain_last_72h_mm"],
    "forecast_rain_24h_mm": ["forecast_rain_24h_mm", "forecast_rain_prob_pct"],
    "forecast_et0_mm": ["forecast_et0_mm"],
    "days_since_irrigation": ["days_since_irrigation", "last_irrigation_mm"],
    "water_applied_7d_mm": ["water_applied_7d_mm"],
}


def _lookup(series: pd.Series, table: dict, attr) -> np.ndarray:
    getter = attr if callable(attr) else (lambda obj: getattr(obj, attr))
    mapping = {name: getter(params) for name, params in table.items()}
    return series.astype(str).str.lower().map(mapping).to_numpy(dtype=float)


def _extraterrestrial_radiation(lat_deg: np.ndarray, doy: np.ndarray) -> np.ndarray:
    phi = np.radians(lat_deg)
    dr = 1.0 + 0.033 * np.cos(2.0 * np.pi / 365.0 * doy)
    delta = 0.409 * np.sin(2.0 * np.pi / 365.0 * doy - 1.39)
    ws = np.arccos(np.clip(-np.tan(phi) * np.tan(delta), -1.0, 1.0))
    return (24.0 * 60.0 / np.pi) * 0.0820 * dr * (
        ws * np.sin(phi) * np.sin(delta) + np.cos(phi) * np.cos(delta) * np.sin(ws)
    )


def engineer_features(raw: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of ``raw`` with all engineered model features added."""
    df = raw.copy()
    for col in RAW_NUMERIC:
        if col not in df.columns:
            df[col] = np.nan
        df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in RAW_CATEGORICAL:
        if col not in df.columns:
            df[col] = "unknown"
        df[col] = df[col].astype(str).str.lower()

    d = df["days_after_planting"].to_numpy(dtype=float)
    l_ini = _lookup(df["crop"], CROPS, lambda c: c.stage_days[0])
    l_dev = _lookup(df["crop"], CROPS, lambda c: c.stage_days[1])
    l_mid = _lookup(df["crop"], CROPS, lambda c: c.stage_days[2])
    l_late = _lookup(df["crop"], CROPS, lambda c: c.stage_days[3])
    kc_ini = _lookup(df["crop"], CROPS, "kc_ini")
    kc_mid = _lookup(df["crop"], CROPS, "kc_mid")
    kc_end = _lookup(df["crop"], CROPS, "kc_end")
    zr_min = _lookup(df["crop"], CROPS, "root_depth_min_m")
    zr_max = _lookup(df["crop"], CROPS, "root_depth_max_m")
    p = _lookup(df["crop"], CROPS, "depletion_fraction")
    fc = _lookup(df["soil_type"], SOILS, "field_capacity")
    wp = _lookup(df["soil_type"], SOILS, "wilting_point")
    sat = _lookup(df["soil_type"], SOILS, "saturation")

    with np.errstate(invalid="ignore", divide="ignore"):
        dd = np.maximum(d, 0.0)
        b1, b2, b3 = l_ini, l_ini + l_dev, l_ini + l_dev + l_mid
        kc = np.where(
            dd < b1, kc_ini,
            np.where(dd < b2, kc_ini + (dd - b1) / l_dev * (kc_mid - kc_ini),
                     np.where(dd < b3, kc_mid,
                              kc_mid + np.minimum(1.0, (dd - b3) / np.maximum(1.0, l_late)) * (kc_end - kc_mid))),
        )
        kc = np.where(np.isnan(d), np.nan, kc)
        stage = np.where(dd < b1, 0.0, np.where(dd < b2, 1.0, np.where(dd < b3, 2.0, 3.0)))
        stage = np.where(np.isnan(d) | np.isnan(b1), np.nan, stage)
        zr = zr_min + np.clip(dd / b2, 0.0, 1.0) * (zr_max - zr_min)
        zr = np.where(np.isnan(d), np.nan, zr)

        taw = 1000.0 * (fc - wp) * zr
        raw_mm = p * taw
        vwc = np.clip(df["soil_moisture_pct"].to_numpy(dtype=float), 0.0, 100.0) / 100.0 * sat
        depletion = np.maximum(0.0, (fc - vwc) * 1000.0 * zr)

        temp = df["temperature_c"].to_numpy(dtype=float)
        tmax = df["tmax_c"].to_numpy(dtype=float)
        tmin = df["tmin_c"].to_numpy(dtype=float)
        tmax_f = np.where(np.isnan(tmax), temp + 6.0, tmax)
        tmin_f = np.where(np.isnan(tmin), temp - 6.0, tmin)
        tmean = (tmax_f + tmin_f) / 2.0
        ra_mm = 0.408 * _extraterrestrial_radiation(
            df["latitude"].to_numpy(dtype=float), df["day_of_year"].to_numpy(dtype=float)
        )
        hargreaves = np.maximum(
            0.0, 0.0023 * (tmean + 17.8) * np.sqrt(np.maximum(0.0, tmax_f - tmin_f)) * ra_mm
        )
        et0_fc = df["forecast_et0_mm"].to_numpy(dtype=float)
        et0_used = np.where(np.isnan(et0_fc), hargreaves, et0_fc)
        etc = kc * et0_used

        rain_fc = df["forecast_rain_24h_mm"].to_numpy(dtype=float)
        prob = df["forecast_rain_prob_pct"].to_numpy(dtype=float)
        prob = np.where(np.isnan(prob), 100.0, np.clip(prob, 0.0, 100.0))
        eff_rain = np.where(np.nan_to_num(rain_fc, nan=0.0) > 2.0,
                            0.8 * (np.nan_to_num(rain_fc, nan=0.0) - 2.0) * prob / 100.0, 0.0)

        dr_end = np.maximum(0.0, depletion + etc - eff_rain)
        baseline = np.where(dr_end > raw_mm, dr_end, 0.0)
        baseline = np.where(np.isnan(dr_end) | np.isnan(raw_mm), np.nan, baseline)

        t_for_vpd = np.where(np.isnan(temp), tmean, temp)
        es = 0.6108 * np.exp(17.27 * t_for_vpd / (t_for_vpd + 237.3))
        rh = np.clip(df["humidity_pct"].to_numpy(dtype=float), 0.0, 100.0)
        vpd = np.maximum(0.0, es * (1.0 - rh / 100.0))

    doy = df["day_of_year"].to_numpy(dtype=float)
    df["growth_stage_idx"] = stage
    df["kc"] = kc
    df["root_depth_m"] = zr
    df["fc_pct"] = fc / sat * 100.0
    df["wp_pct"] = wp / sat * 100.0
    df["taw_mm"] = taw
    df["raw_mm"] = raw_mm
    df["depletion_mm"] = depletion
    df["depletion_frac"] = depletion / taw
    df["depletion_excess_mm"] = depletion - raw_mm
    df["et0_hargreaves_mm"] = hargreaves
    df["etc_est_mm"] = etc
    df["vpd_kpa"] = vpd
    df["effective_forecast_rain_mm"] = eff_rain
    df["baseline_need_mm"] = baseline
    df["doy_sin"] = np.sin(2.0 * np.pi * doy / 365.0)
    df["doy_cos"] = np.cos(2.0 * np.pi * doy / 365.0)
    df["n_missing"] = df[KEY_INPUTS].isna().sum(axis=1).astype(float)
    return df
