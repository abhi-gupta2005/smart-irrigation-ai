"""Training-data generator for the water-requirement models.

IMPORTANT – WHAT THIS DATA IS
-----------------------------
No open, field-measured dataset contains all the inputs this project uses (soil-moisture
probe, crop stage, weather forecast, irrigation history *and* a ground-truth water
requirement). The training set is therefore produced by a daily FAO-56 root-zone
water-balance simulation (Allen et al., 1998, chapter 8) driven by a stochastic weather
generator whose monthly normals approximate five Indian agro-climatic zones.

* The TARGET (``irrigation_need_mm``) is computed from the *true* simulated state and the
  *actual* weather of the coming day: the net depth that refills the root zone to field
  capacity if, without irrigation, depletion would exceed the readily available water.
* The FEATURES are what a real installation would see: a noisy soil-moisture reading,
  imperfect weather forecasts, rounded irrigation history and randomly missing values.

So the learning problem is realistic (noisy, incomplete inputs -> agronomic target), but
the data is SIMULATED, not measured. Reported model metrics describe performance on this
simulation. Field validation and retraining with logged data
(``python -m ai_engine.training.retrain``) are required before trusting absolute
accuracy on a real farm. The climate normals are approximations for simulation only.

Usage:  python -m ai_engine.data_processing.dataset_generator --seasons 600 --seed 42
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from . import fao56
from .agronomy import CROPS, SOILS, CropParams, SoilParams, vwc_to_pct

GENERATOR_VERSION = "1.0"
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_PATH = DATA_DIR / "water_training.csv"

# Approximate monthly climate normals (Jan..Dec) used ONLY to drive the simulation.
CLIMATES: Dict[str, dict] = {
    "indo_gangetic_plain": dict(
        lat=26.8, elev=120, wind=1.8,
        tmax=[22, 26, 32, 38, 40, 38, 33, 32, 33, 32, 28, 23],
        tmin=[8, 11, 16, 22, 26, 28, 26, 26, 24, 19, 13, 9],
        rh=[70, 60, 45, 35, 40, 60, 80, 83, 78, 65, 62, 70],
        rain=[18, 15, 8, 6, 20, 110, 280, 270, 180, 40, 5, 8],
        wet_days=[1.5, 1.3, 0.9, 0.6, 1.6, 6, 12, 12, 8, 2, 0.4, 0.8]),
    "semi_arid_west": dict(
        lat=26.9, elev=400, wind=2.4,
        tmax=[23, 26, 32, 37, 40, 39, 34, 32, 34, 34, 29, 24],
        tmin=[8, 11, 16, 22, 26, 27, 26, 24, 23, 19, 13, 9],
        rh=[50, 42, 30, 25, 30, 48, 72, 78, 65, 42, 42, 50],
        rain=[8, 10, 5, 5, 15, 60, 200, 190, 80, 15, 5, 4],
        wet_days=[0.7, 0.8, 0.5, 0.5, 1.3, 4, 10, 10, 4.5, 1, 0.4, 0.4]),
    "deccan_plateau": dict(
        lat=18.0, elev=550, wind=2.6,
        tmax=[30, 33, 36, 38, 37, 32, 28, 28, 29, 31, 30, 29],
        tmin=[12, 14, 18, 21, 23, 23, 22, 21, 21, 19, 15, 12],
        rh=[50, 42, 36, 38, 50, 72, 82, 84, 80, 65, 55, 52],
        rain=[2, 1, 3, 12, 35, 140, 180, 120, 130, 80, 25, 5],
        wet_days=[0.2, 0.1, 0.4, 1, 2.5, 9, 13, 10, 8, 5, 1.8, 0.4]),
    "humid_coastal_south": dict(
        lat=12.0, elev=20, wind=2.8,
        tmax=[29, 31, 33, 35, 38, 37, 35, 35, 34, 32, 29, 28],
        tmin=[21, 22, 23, 26, 28, 27, 26, 26, 25, 24, 23, 21],
        rh=[75, 72, 72, 72, 65, 60, 65, 68, 72, 78, 80, 78],
        rain=[25, 10, 10, 15, 50, 50, 90, 120, 120, 270, 350, 140],
        wet_days=[1.5, 0.8, 0.5, 0.9, 2, 4, 7, 8, 7, 10, 11, 6]),
    "northwest_plains": dict(
        lat=30.9, elev=245, wind=1.7,
        tmax=[18, 22, 28, 35, 39, 39, 34, 33, 33, 32, 26, 20],
        tmin=[6, 9, 13, 19, 23, 26, 27, 26, 23, 17, 11, 7],
        rh=[78, 70, 60, 40, 35, 50, 75, 80, 72, 62, 65, 75],
        rain=[25, 35, 25, 15, 25, 70, 210, 190, 100, 15, 8, 15],
        wet_days=[2, 2.5, 2, 1.3, 1.8, 4.5, 9, 9, 4.5, 1, 0.6, 1.2]),
}

# Typical sowing windows (day-of-year ranges) – rabi, kharif and vegetable seasons.
SOWING_WINDOWS: Dict[str, List[tuple]] = {
    "wheat": [(298, 340)], "mustard": [(288, 320)], "chickpea": [(288, 325)], "potato": [(283, 320)],
    "rice": [(160, 200)], "maize": [(160, 195), (30, 60)], "cotton": [(120, 165)],
    "soybean": [(165, 195)], "groundnut": [(160, 195), (15, 45)], "sugarcane": [(40, 80)],
    "tomato": [(180, 215), (290, 330), (20, 50)], "onion": [(290, 335), (150, 180)],
    "chilli": [(170, 210), (270, 300)], "cabbage": [(250, 300)],
}

POLICIES = ("optimal", "deficit", "frequent", "fixed_interval", "erratic")
POLICY_WEIGHTS = (0.30, 0.20, 0.15, 0.20, 0.15)
SOIL_WEIGHTS = {"sand": 0.05, "loamy_sand": 0.08, "sandy_loam": 0.2, "loam": 0.25, "silt_loam": 0.15,
                "clay_loam": 0.15, "silty_clay": 0.05, "clay": 0.07}
MAX_SEASON_DAYS = 180

MISSING_RATES = {
    "soil_moisture_pct": 0.04, "temperature_c": 0.02, "humidity_pct": 0.03, "wind_ms": 0.10,
    "solar_mj": 0.15, "forecast_et0_mm": 0.10, "forecast_rain_24h_mm": 0.03, "tmax_c": 0.05, "tmin_c": 0.05,
}


def _month(doy: int) -> int:
    return (date(2023, 1, 1) + timedelta(days=int(doy) - 1)).month - 1


def _daily_weather(rng: np.random.Generator, climate: dict, doy: int, lat: float, wet_prev: bool) -> dict:
    m = _month(doy)
    p_wet = min(0.9, climate["wet_days"][m] / 30.0)
    p01 = 0.75 * p_wet
    p11 = min(0.95, 0.25 + p01)
    wet = rng.random() < (p11 if wet_prev else p01)
    rain = 0.0
    if wet:
        mean_wet = climate["rain"][m] / max(0.3, climate["wet_days"][m])
        rain = float(rng.gamma(0.8, mean_wet / 0.8))
    tmax = rng.normal(climate["tmax"][m], 2.0) - (2.0 if wet else 0.0)
    tmin = rng.normal(climate["tmin"][m], 1.8)
    tmax = max(tmax, tmin + 2.0)
    rh = float(np.clip(rng.normal(climate["rh"][m], 6.0) + (10.0 if wet else 0.0), 15.0, 98.0))
    wind = float(np.clip(rng.gamma(4.0, climate["wind"] / 4.0), 0.3, 8.0))
    sunshine = rng.beta(2.0, 4.0) if wet else rng.beta(6.0, 2.0)
    ra = fao56.extraterrestrial_radiation(lat, doy)
    solar = (0.25 + 0.5 * sunshine) * ra
    return dict(wet=wet, rain=rain, tmax=float(tmax), tmin=float(tmin), rh=rh, wind=wind, solar=float(solar))


def _forecast_rain(rng: np.random.Generator, rain: float) -> tuple[float, float]:
    """Imperfect 24 h forecast (amount, probability) for an actual rain amount."""
    if rain > 0.5:
        if rng.random() < 0.15:  # missed event
            return 0.0, float(rng.beta(1.5, 6.0) * 100.0)
        return float(rain * rng.lognormal(0.0, 0.5)), float(rng.beta(5.0, 2.0) * 100.0)
    if rng.random() < 0.08:  # false alarm
        return float(rng.gamma(1.0, 4.0)), float(rng.beta(3.0, 3.0) * 100.0)
    return 0.0, float(rng.beta(1.2, 8.0) * 100.0)


def simulate_season(rng: np.random.Generator, season_id: int, crop: CropParams, soil: SoilParams,
                    climate_name: str, plant_doy: int, policy: str) -> List[dict]:
    climate = CLIMATES[climate_name]
    lat = float(climate["lat"] + rng.normal(0.0, 0.8))
    start_das = 0
    length = crop.season_days
    if length > MAX_SEASON_DAYS:
        start_das = int(rng.integers(0, length - MAX_SEASON_DAYS + 1))
        length = MAX_SEASON_DAYS

    fixed_interval = int(rng.integers(3, 11))
    fixed_amount = float(rng.uniform(10.0, 40.0))
    runoff_extra = 0.1 if soil.name in ("clay", "silty_clay", "clay_loam") else 0.0

    zr_prev = fao56.root_depth_m(crop, start_das)
    depletion = float(rng.uniform(0.0, 0.6)) * fao56.total_available_water_mm(soil, zr_prev)
    wet_prev = False
    rain_hist: List[float] = [0.0, 0.0, 0.0]
    irrigations: List[tuple] = []  # (day_index, applied_mm)
    rows: List[dict] = []

    for i in range(length):
        das = start_das + i
        doy = (plant_doy + das - 1) % 365 + 1
        w = _daily_weather(rng, climate, doy, lat, wet_prev)
        wet_prev = w["wet"]
        et0 = fao56.et0_penman_monteith(w["tmax"], w["tmin"], w["rh"], w["wind"], w["solar"], lat, doy,
                                        climate["elev"])
        kc = fao56.kc_for_day(crop, das)
        zr = fao56.root_depth_m(crop, das)
        taw = fao56.total_available_water_mm(soil, zr)
        raw = fao56.readily_available_water_mm(soil, crop, zr)
        depletion = min(depletion * zr / zr_prev, taw)  # deeper roots explore equally depleted soil
        zr_prev = zr
        dr_start = depletion

        etc_pot = kc * et0
        etc_act = fao56.stress_coefficient(dr_start, taw, raw) * etc_pot
        runoff = (0.15 + runoff_extra) if w["rain"] > 10.0 else 0.0
        infiltrated = w["rain"] * (1.0 - runoff)

        dr_no_irrigation = float(np.clip(dr_start - infiltrated + etc_pot, 0.0, taw))
        target = dr_no_irrigation if dr_no_irrigation > raw else 0.0

        # ---- what the installation observes on the morning of this day -------------------
        moisture_true = vwc_to_pct(soil.field_capacity - dr_start / (1000.0 * zr), soil)
        fc_rain, fc_prob = _forecast_rain(rng, w["rain"])
        last = irrigations[-1] if irrigations else None
        row = {
            "season_id": season_id, "climate": climate_name, "policy": policy,
            "soil_moisture_pct": float(np.clip(moisture_true + rng.normal(0.0, 2.0), 0.0, 100.0)),
            "soil_type": soil.name, "crop": crop.name, "days_after_planting": das,
            "temperature_c": (w["tmax"] + w["tmin"]) / 2.0 + rng.normal(0.0, 1.0),
            "tmax_c": w["tmax"] + rng.normal(0.0, 1.2), "tmin_c": w["tmin"] + rng.normal(0.0, 1.2),
            "humidity_pct": float(np.clip(w["rh"] + rng.normal(0.0, 5.0), 5.0, 100.0)),
            "wind_ms": max(0.1, w["wind"] * rng.normal(1.0, 0.2)),
            "solar_mj": max(0.5, w["solar"] * rng.normal(1.0, 0.15)),
            "rain_last_24h_mm": max(0.0, rain_hist[-1] * rng.normal(1.0, 0.1)),
            "rain_last_72h_mm": max(0.0, sum(rain_hist[-3:]) * rng.normal(1.0, 0.1)),
            "forecast_rain_24h_mm": fc_rain, "forecast_rain_prob_pct": fc_prob,
            "forecast_et0_mm": max(0.1, et0 * rng.normal(1.0, 0.12)),
            "latitude": lat, "day_of_year": doy,
            "days_since_irrigation": float(min(30, i - last[0])) if last else 30.0,
            "last_irrigation_mm": float(last[1]) if last else 0.0,
            "water_applied_7d_mm": float(sum(mm for day, mm in irrigations if i - day <= 7)),
            "irrigation_need_mm": round(target, 2),
        }
        for name, rate in MISSING_RATES.items():
            if rng.random() < rate:
                row[name] = np.nan
        rows.append(row)

        # ---- what the farmer actually does (creates a wide variety of soil states) ---------
        applied = 0.0
        if policy == "optimal" and target > 0:
            applied = target * rng.normal(1.0, 0.05)
        elif policy == "deficit" and dr_no_irrigation > 1.25 * raw:
            applied = 0.75 * dr_no_irrigation
        elif policy == "frequent" and dr_no_irrigation > 0.5 * raw:
            applied = dr_no_irrigation
        elif policy == "fixed_interval" and i % fixed_interval == 0 and rain_hist[-1] < 10.0:
            applied = fixed_amount
        elif policy == "erratic" and rng.random() < 0.12:
            applied = float(rng.uniform(5.0, 45.0))
        applied = max(0.0, float(applied))
        if applied > 0:
            irrigations.append((i, round(applied, 1)))
        depletion = float(np.clip(dr_start - infiltrated - applied + etc_act, 0.0, taw))
        rain_hist.append(w["rain"])
    return rows


def generate_dataset(n_seasons: int = 600, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    crops = list(CROPS.values())
    soils = [SOILS[name] for name in SOIL_WEIGHTS]
    soil_p = np.array(list(SOIL_WEIGHTS.values()))
    soil_p = soil_p / soil_p.sum()
    climates = list(CLIMATES)
    rows: List[dict] = []
    for season_id in range(n_seasons):
        crop = crops[season_id % len(crops)]  # balanced over crops
        soil = soils[int(rng.choice(len(soils), p=soil_p))]
        climate = climates[int(rng.integers(0, len(climates)))]
        window = SOWING_WINDOWS[crop.name][int(rng.integers(0, len(SOWING_WINDOWS[crop.name])))]
        plant_doy = int(rng.integers(window[0], window[1] + 1))
        policy = str(rng.choice(POLICIES, p=POLICY_WEIGHTS))
        rows.extend(simulate_season(rng, season_id, crop, soil, climate, plant_doy, policy))
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seasons", type=int, default=600)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=DEFAULT_PATH)
    args = parser.parse_args()
    df = generate_dataset(args.seasons, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)
    share = (df["irrigation_need_mm"] > 0).mean() * 100.0
    print(f"Wrote {len(df):,} rows / {df['season_id'].nunique()} field-seasons to {args.out}")
    print(f"Days needing irrigation: {share:.1f} %  |  mean need on those days: "
          f"{df.loc[df['irrigation_need_mm'] > 0, 'irrigation_need_mm'].mean():.1f} mm")


if __name__ == "__main__":
    main()
