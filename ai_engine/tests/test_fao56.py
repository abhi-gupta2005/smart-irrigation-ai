"""FAO-56 equations checked against worked examples from FAO Irrigation and Drainage Paper 56."""
import math

import pytest

from ai_engine.data_processing import fao56
from ai_engine.data_processing.agronomy import (
    CROPS, SOILS, field_capacity_pct, get_crop, get_soil, pct_to_vwc, suggested_thresholds, vwc_to_pct,
)


def test_saturation_vapour_pressure_matches_fao_table():
    # FAO-56 example 3: e0(24.5 C) = 3.075 kPa, e0(15 C) = 1.705 kPa
    assert fao56.saturation_vapour_pressure(24.5) == pytest.approx(3.075, abs=0.003)
    assert fao56.saturation_vapour_pressure(15.0) == pytest.approx(1.705, abs=0.003)


def test_extraterrestrial_radiation_example_8():
    # FAO-56 example 8: 20 S on 3 September (day 246) -> Ra = 32.2 MJ m-2 day-1
    assert fao56.extraterrestrial_radiation(-20.0, 246) == pytest.approx(32.2, abs=0.15)


def test_penman_monteith_example_18():
    # FAO-56 example 18 (Brussels, 6 July): Tmax 21.5, Tmin 12.3, wind 2.078 m/s, Rs 22.07 -> ET0 = 3.9 mm
    # The example uses RHmax/RHmin; RHmean 73.5 % reproduces its actual vapour pressure of ~1.41 kPa.
    et0 = fao56.et0_penman_monteith(21.5, 12.3, 73.5, 2.078, 22.07, 50.8, 187, elevation_m=100)
    assert et0 == pytest.approx(3.9, abs=0.2)


def test_hargreaves_is_plausible_and_monotonic():
    cool = fao56.et0_hargreaves(22, 10, 26.8, 15)
    hot = fao56.et0_hargreaves(40, 26, 26.8, 150)
    assert 1.0 < cool < 4.0 < hot < 10.0
    assert fao56.et0_hargreaves(30, 30, 26.8, 150) == 0.0  # no diurnal range -> zero by definition


def test_kc_curve_and_growth_stages():
    wheat = get_crop("wheat")  # stages 15 / 25 / 50 / 30
    assert fao56.kc_for_day(wheat, 0) == wheat.kc_ini
    assert fao56.kc_for_day(wheat, 27) == pytest.approx((wheat.kc_ini + wheat.kc_mid) / 2, abs=0.03)
    assert fao56.kc_for_day(wheat, 60) == wheat.kc_mid
    assert fao56.kc_for_day(wheat, 120) == pytest.approx(wheat.kc_end)
    assert fao56.kc_for_day(wheat, 400) == pytest.approx(wheat.kc_end)  # clamped after harvest date
    assert [fao56.growth_stage(wheat, d) for d in (0, 14, 15, 39, 40, 89, 90, 500)] == [
        "initial", "initial", "development", "development", "mid_season", "mid_season", "late_season",
        "late_season"]
    assert fao56.representative_day(wheat, "mid_season") == 65
    assert fao56.root_depth_m(wheat, 0) == wheat.root_depth_min_m
    assert fao56.root_depth_m(wheat, 40) == wheat.root_depth_max_m


def test_soil_water_terms():
    loam, wheat = get_soil("loam"), get_crop("wheat")
    taw = fao56.total_available_water_mm(loam, 1.0)
    assert taw == pytest.approx(130.0)  # 1000 * (0.25 - 0.12) * 1.0
    raw = fao56.readily_available_water_mm(loam, wheat, 1.0)
    assert raw == pytest.approx(71.5)
    fc_pct = field_capacity_pct(loam)
    assert fao56.depletion_from_moisture_mm(fc_pct, loam, 1.0) == pytest.approx(0.0, abs=1e-6)
    assert fao56.depletion_from_moisture_mm(100, loam, 1.0) == 0.0  # wetter than FC is not "negative depletion"
    assert vwc_to_pct(pct_to_vwc(37.0, loam), loam) == pytest.approx(37.0)
    assert fao56.stress_coefficient(50, taw, raw) == 1.0
    assert fao56.stress_coefficient(taw, taw, raw) == 0.0
    assert 0 < fao56.stress_coefficient(100, taw, raw) < 1


def test_effective_rainfall():
    assert fao56.effective_rainfall_mm(1.5) == 0.0
    assert fao56.effective_rainfall_mm(12.0) == pytest.approx(8.0)
    assert fao56.effective_rainfall_mm(12.0, 50) == pytest.approx(4.0)


def test_reference_tables_are_consistent():
    assert len(CROPS) >= 14 and len(SOILS) == 8
    for crop in CROPS.values():
        assert 0 < crop.kc_ini < crop.kc_mid <= 1.3 and 0 < crop.depletion_fraction < 1
        assert all(d > 0 for d in crop.stage_days) and crop.root_depth_min_m < crop.root_depth_max_m
    for soil in SOILS.values():
        assert 0 < soil.wilting_point < soil.field_capacity < soil.saturation < 0.6
    with pytest.raises(KeyError):
        get_crop("dragonfruit")
    t = suggested_thresholds("loam", "wheat")
    assert t["wilting_point_pct"] < t["moisture_min_pct"] < t["moisture_target_pct"]
    assert math.isclose(t["moisture_target_pct"], round(0.25 / 0.463 * 100, 1))
