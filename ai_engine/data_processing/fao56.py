"""FAO-56 reference equations used as the scientific baseline of the project.

Implements (Allen et al., 1998, FAO Irrigation and Drainage Paper 56):
* extraterrestrial radiation Ra (eq. 21) and clear-sky radiation Rso (eq. 37)
* reference evapotranspiration ET0 – Penman-Monteith (eq. 6) and Hargreaves (eq. 52)
* single crop coefficient curve Kc (chapter 6) -> crop evapotranspiration ETc = Kc * ET0
* root-zone water balance terms: TAW (eq. 82), RAW (eq. 83), stress factor Ks (eq. 84)

All functions are pure and unit-tested (ai_engine/tests/test_fao56.py).
"""
from __future__ import annotations

import math

from .agronomy import GROWTH_STAGES, CropParams, SoilParams, pct_to_vwc

SOLAR_CONSTANT = 0.0820  # MJ m-2 min-1


def saturation_vapour_pressure(temp_c: float) -> float:
    """e0(T) in kPa (eq. 11)."""
    return 0.6108 * math.exp(17.27 * temp_c / (temp_c + 237.3))


def vapour_pressure_deficit(temp_c: float, rh_pct: float) -> float:
    """VPD in kPa from mean temperature and relative humidity."""
    es = saturation_vapour_pressure(temp_c)
    return max(0.0, es * (1.0 - min(100.0, max(0.0, rh_pct)) / 100.0))


def extraterrestrial_radiation(latitude_deg: float, day_of_year: int) -> float:
    """Daily extraterrestrial radiation Ra in MJ m-2 day-1 (eq. 21)."""
    phi = math.radians(latitude_deg)
    dr = 1.0 + 0.033 * math.cos(2.0 * math.pi / 365.0 * day_of_year)
    delta = 0.409 * math.sin(2.0 * math.pi / 365.0 * day_of_year - 1.39)
    x = -math.tan(phi) * math.tan(delta)
    x = min(1.0, max(-1.0, x))
    ws = math.acos(x)
    return (24.0 * 60.0 / math.pi) * SOLAR_CONSTANT * dr * (
        ws * math.sin(phi) * math.sin(delta) + math.cos(phi) * math.cos(delta) * math.sin(ws)
    )


def clear_sky_radiation(ra: float, elevation_m: float = 100.0) -> float:
    """Rso in MJ m-2 day-1 (eq. 37)."""
    return (0.75 + 2e-5 * elevation_m) * ra


def et0_penman_monteith(
    tmax_c: float,
    tmin_c: float,
    rh_mean_pct: float,
    wind_2m_ms: float,
    solar_rad_mj: float,
    latitude_deg: float,
    day_of_year: int,
    elevation_m: float = 100.0,
) -> float:
    """FAO-56 Penman-Monteith reference evapotranspiration (mm/day), eq. 6.

    Uses RHmean for actual vapour pressure (eq. 19) and assumes soil heat flux G = 0
    for daily time steps.
    """
    tmean = (tmax_c + tmin_c) / 2.0
    es = (saturation_vapour_pressure(tmax_c) + saturation_vapour_pressure(tmin_c)) / 2.0
    ea = min(100.0, max(1.0, rh_mean_pct)) / 100.0 * es
    delta = 4098.0 * saturation_vapour_pressure(tmean) / (tmean + 237.3) ** 2
    pressure = 101.3 * ((293.0 - 0.0065 * elevation_m) / 293.0) ** 5.26
    gamma = 0.000665 * pressure

    ra = extraterrestrial_radiation(latitude_deg, day_of_year)
    rso = max(0.1, clear_sky_radiation(ra, elevation_m))
    rs = min(max(0.0, solar_rad_mj), rso)
    rns = 0.77 * rs  # albedo 0.23
    sigma = 4.903e-9
    tmax_k4 = (tmax_c + 273.16) ** 4
    tmin_k4 = (tmin_c + 273.16) ** 4
    rel_sw = min(1.0, max(0.3, rs / rso))
    rnl = sigma * (tmax_k4 + tmin_k4) / 2.0 * (0.34 - 0.14 * math.sqrt(ea)) * (1.35 * rel_sw - 0.35)
    rn = rns - rnl

    u2 = max(0.0, wind_2m_ms)
    numerator = 0.408 * delta * rn + gamma * 900.0 / (tmean + 273.0) * u2 * (es - ea)
    denominator = delta + gamma * (1.0 + 0.34 * u2)
    return max(0.0, numerator / denominator)


def et0_hargreaves(tmax_c: float, tmin_c: float, latitude_deg: float, day_of_year: int) -> float:
    """Hargreaves-Samani ET0 (mm/day), eq. 52. Needs only temperature and location."""
    tmean = (tmax_c + tmin_c) / 2.0
    ra_mm = 0.408 * extraterrestrial_radiation(latitude_deg, day_of_year)
    return max(0.0, 0.0023 * (tmean + 17.8) * math.sqrt(max(0.0, tmax_c - tmin_c)) * ra_mm)


def growth_stage(crop: CropParams, days_after_planting: int) -> str:
    """Growth stage name for a given crop age (clamped to the late-season stage)."""
    d = max(0, int(days_after_planting))
    boundary = 0
    for stage, length in zip(GROWTH_STAGES, crop.stage_days):
        boundary += length
        if d < boundary:
            return stage
    return GROWTH_STAGES[-1]


def representative_day(crop: CropParams, stage: str) -> int:
    """Mid-point (days after planting) of a named growth stage."""
    start = 0
    for name, length in zip(GROWTH_STAGES, crop.stage_days):
        if name == stage:
            return start + length // 2
        start += length
    raise KeyError(f"Unknown growth stage '{stage}'")


def kc_for_day(crop: CropParams, days_after_planting: int) -> float:
    """Single crop coefficient Kc on a given day (FAO-56 Kc curve, linear interpolation)."""
    l_ini, l_dev, l_mid, l_late = crop.stage_days
    d = max(0, int(days_after_planting))
    if d < l_ini:
        return crop.kc_ini
    if d < l_ini + l_dev:
        frac = (d - l_ini) / float(l_dev)
        return crop.kc_ini + frac * (crop.kc_mid - crop.kc_ini)
    if d < l_ini + l_dev + l_mid:
        return crop.kc_mid
    frac = min(1.0, (d - l_ini - l_dev - l_mid) / float(max(1, l_late)))
    return crop.kc_mid + frac * (crop.kc_end - crop.kc_mid)


def root_depth_m(crop: CropParams, days_after_planting: int) -> float:
    """Effective rooting depth; grows linearly until the start of mid-season."""
    l_ini, l_dev, _, _ = crop.stage_days
    frac = min(1.0, max(0.0, days_after_planting / float(l_ini + l_dev)))
    return crop.root_depth_min_m + frac * (crop.root_depth_max_m - crop.root_depth_min_m)


def total_available_water_mm(soil: SoilParams, root_depth: float) -> float:
    """TAW = 1000 (FC - WP) Zr (eq. 82)."""
    return 1000.0 * (soil.field_capacity - soil.wilting_point) * root_depth


def readily_available_water_mm(soil: SoilParams, crop: CropParams, root_depth: float) -> float:
    """RAW = p * TAW (eq. 83)."""
    return crop.depletion_fraction * total_available_water_mm(soil, root_depth)


def depletion_from_moisture_mm(moisture_pct: float, soil: SoilParams, root_depth: float) -> float:
    """Root-zone depletion Dr (mm) implied by a relative soil-moisture reading."""
    vwc = pct_to_vwc(moisture_pct, soil)
    return max(0.0, (soil.field_capacity - vwc) * 1000.0 * root_depth)


def stress_coefficient(depletion_mm: float, taw_mm: float, raw_mm: float) -> float:
    """Water stress coefficient Ks (eq. 84)."""
    if depletion_mm <= raw_mm or taw_mm <= raw_mm:
        return 1.0
    return max(0.0, (taw_mm - depletion_mm) / (taw_mm - raw_mm))


def effective_rainfall_mm(rain_mm: float, probability_pct: float = 100.0) -> float:
    """Planning estimate of rain that will actually reach the root zone.

    Fixed-fraction method: light showers (< 2 mm) are ignored as canopy interception /
    evaporation, 80 % of the remainder is assumed effective, weighted by forecast
    probability.
    """
    if rain_mm is None or rain_mm <= 2.0:
        return 0.0
    prob = min(100.0, max(0.0, probability_pct if probability_pct is not None else 100.0)) / 100.0
    return 0.8 * (rain_mm - 2.0) * prob
