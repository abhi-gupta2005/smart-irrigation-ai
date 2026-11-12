"""Agronomic reference tables shared by the ML pipeline, the ET baseline and the backend.

Sources
-------
* Crop coefficients (Kc), growth-stage lengths, maximum root depth and depletion
  fraction ``p``: FAO Irrigation and Drainage Paper No. 56 (Allen et al., 1998),
  Tables 11, 12 and 22. Values are representative mid-range figures; FAO-56 gives
  ranges that vary with cultivar, climate and planting date, so they should be
  reviewed against local agronomy guidance before field use.
* Soil water characteristics (field capacity / wilting point): FAO-56 Table 19
  (mid-range). Saturation (total porosity): Rawls, Brakensiek & Saxton (1982).

The capacitive soil-moisture probe is calibrated so that 0 % = air-dry reading and
100 % = saturated reading (see docs/hardware/SENSOR_CALIBRATION.md). The helpers
below convert that relative percentage to volumetric water content (m3/m3) using
the saturation value of the selected soil type.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple


@dataclass(frozen=True)
class CropParams:
    name: str
    category: str
    kc_ini: float
    kc_mid: float
    kc_end: float
    stage_days: Tuple[int, int, int, int]  # initial, development, mid-season, late-season
    root_depth_max_m: float
    depletion_fraction: float  # p: fraction of TAW that can be depleted before stress
    root_depth_min_m: float = 0.15

    @property
    def season_days(self) -> int:
        return sum(self.stage_days)


@dataclass(frozen=True)
class SoilParams:
    name: str
    label: str
    field_capacity: float  # m3/m3
    wilting_point: float  # m3/m3
    saturation: float  # m3/m3
    infiltration_mm_h: float  # typical basic infiltration rate


CROPS: Dict[str, CropParams] = {
    c.name: c
    for c in [
        CropParams("wheat", "cereal", 0.30, 1.15, 0.30, (15, 25, 50, 30), 1.2, 0.55),
        CropParams("rice", "cereal", 1.05, 1.20, 0.75, (30, 30, 60, 30), 0.6, 0.20),
        CropParams("maize", "cereal", 0.30, 1.20, 0.45, (20, 35, 40, 30), 1.2, 0.55),
        CropParams("cotton", "fibre", 0.35, 1.18, 0.60, (30, 50, 60, 55), 1.3, 0.65),
        CropParams("sugarcane", "sugar", 0.40, 1.25, 0.75, (30, 50, 180, 60), 1.5, 0.65),
        CropParams("tomato", "vegetable", 0.60, 1.15, 0.80, (30, 40, 45, 30), 1.0, 0.40),
        CropParams("potato", "vegetable", 0.50, 1.15, 0.75, (25, 30, 45, 30), 0.5, 0.35),
        CropParams("onion", "vegetable", 0.70, 1.05, 0.75, (15, 25, 70, 40), 0.45, 0.30),
        CropParams("chilli", "vegetable", 0.60, 1.05, 0.90, (30, 35, 40, 20), 0.75, 0.30),
        CropParams("cabbage", "vegetable", 0.70, 1.05, 0.95, (40, 60, 50, 15), 0.65, 0.45),
        CropParams("soybean", "legume", 0.40, 1.15, 0.50, (20, 30, 60, 25), 0.95, 0.50),
        CropParams("groundnut", "legume", 0.40, 1.15, 0.60, (25, 35, 45, 25), 0.75, 0.50),
        CropParams("chickpea", "legume", 0.40, 1.00, 0.35, (20, 30, 40, 20), 0.8, 0.50),
        CropParams("mustard", "oilseed", 0.35, 1.10, 0.35, (25, 35, 45, 25), 1.2, 0.60),
    ]
}

SOILS: Dict[str, SoilParams] = {
    s.name: s
    for s in [
        SoilParams("sand", "Sand", 0.12, 0.045, 0.437, 30.0),
        SoilParams("loamy_sand", "Loamy sand", 0.15, 0.065, 0.437, 25.0),
        SoilParams("sandy_loam", "Sandy loam", 0.23, 0.11, 0.453, 20.0),
        SoilParams("loam", "Loam", 0.25, 0.12, 0.463, 13.0),
        SoilParams("silt_loam", "Silt loam", 0.29, 0.15, 0.501, 10.0),
        SoilParams("clay_loam", "Clay loam", 0.335, 0.205, 0.464, 8.0),
        SoilParams("silty_clay", "Silty clay", 0.36, 0.23, 0.479, 5.0),
        SoilParams("clay", "Clay", 0.36, 0.22, 0.475, 3.0),
    ]
}

GROWTH_STAGES = ("initial", "development", "mid_season", "late_season")
SOIL_TYPES = tuple(SOILS.keys())
CROP_NAMES = tuple(CROPS.keys())


def get_crop(name: str) -> CropParams:
    key = (name or "").strip().lower()
    if key not in CROPS:
        raise KeyError(f"Unknown crop '{name}'. Known crops: {', '.join(CROP_NAMES)}")
    return CROPS[key]


def get_soil(name: str) -> SoilParams:
    key = (name or "").strip().lower()
    if key not in SOILS:
        raise KeyError(f"Unknown soil type '{name}'. Known soil types: {', '.join(SOIL_TYPES)}")
    return SOILS[key]


def pct_to_vwc(moisture_pct: float, soil: SoilParams) -> float:
    """Relative sensor percentage (0-100) -> volumetric water content (m3/m3)."""
    pct = min(100.0, max(0.0, float(moisture_pct)))
    return pct / 100.0 * soil.saturation


def vwc_to_pct(vwc: float, soil: SoilParams) -> float:
    """Volumetric water content (m3/m3) -> relative sensor percentage (0-100)."""
    return min(100.0, max(0.0, vwc / soil.saturation * 100.0))


def field_capacity_pct(soil: SoilParams) -> float:
    return vwc_to_pct(soil.field_capacity, soil)


def wilting_point_pct(soil: SoilParams) -> float:
    return vwc_to_pct(soil.wilting_point, soil)


def suggested_thresholds(soil_type: str, crop_name: str | None = None) -> dict:
    """Suggest irrigation thresholds (sensor %) for a soil / crop combination.

    * ``moisture_min_pct``  – moisture at which readily available water is used up
      (FC - p * (FC - WP)); irrigating below this avoids crop water stress.
    * ``moisture_target_pct`` – field capacity; refilling beyond it only causes drainage.
    """
    soil = get_soil(soil_type)
    p = get_crop(crop_name).depletion_fraction if crop_name and crop_name.lower() in CROPS else 0.5
    trigger_vwc = soil.field_capacity - p * (soil.field_capacity - soil.wilting_point)
    return {
        "moisture_min_pct": round(vwc_to_pct(trigger_vwc, soil), 1),
        "moisture_target_pct": round(field_capacity_pct(soil), 1),
        "wilting_point_pct": round(wilting_point_pct(soil), 1),
    }
