"""Decision engine + safety validation (pure unit tests, no database)."""
import pytest

from app.services.decision_engine import (
    DeviceState, IrrigationRequest, PredictionSummary, SensorSnapshot, UsageState, WeatherOutlook,
    ZoneLimits, decide,
)

LIMITS = ZoneLimits(moisture_min_pct=30, moisture_target_pct=55, max_duration_s=600, max_litres_per_event=60,
                    max_daily_litres=200, min_tank_level_pct=15, min_interval_minutes=60,
                    rain_defer_probability_pct=60, rain_defer_mm=3, flow_rate_lpm=8)
DEVICE = DeviceState(assigned=True, online=True, reachable=True)
GOOD = SensorSnapshot(soil_moisture_pct=25, tank_level_pct=80, rain_detected=False, age_s=10)
NO_WEATHER = WeatherOutlook(available=False)
NEED = PredictionSummary(available=True, irrigation_required=True, water_litres=40, confidence="high",
                         model_version="xgboost v1", prediction_id="p1")
NO_NEED = PredictionSummary(available=True, irrigation_required=False, water_litres=0)


def run(trigger="ai_auto", *, limits=LIMITS, device=DEVICE, sensors=GOOD, weather=NO_WEATHER,
        prediction=NEED, usage=None, duration_s=None, litres=None):
    return decide(IrrigationRequest(trigger=trigger, duration_s=duration_s, litres=litres), limits, device,
                  sensors, weather, prediction, usage or UsageState())


def failed(decision):
    return {c.name for c in decision.failed_checks}


# ------------------------------------------------------------------ AI-assisted mode
def test_ai_irrigates_predicted_amount_when_all_checks_pass():
    d = run()
    assert d.approved and d.action == "irrigate"
    assert d.litres == 40 and d.litres_cap == 40
    assert d.duration_s == 375  # 300 s at 8 L/min + 25 % time margin (the volume is the primary stop)
    assert d.prediction_id == "p1" and not failed(d)


def test_ai_skips_when_soil_is_at_target_even_if_model_says_irrigate():
    d = run(sensors=SensorSnapshot(soil_moisture_pct=60, tank_level_pct=80, age_s=5))
    assert not d.approved and d.action == "skip" and "target" in d.summary


def test_ai_skips_when_model_sees_no_need_and_moisture_is_in_range():
    d = run(prediction=NO_NEED, sensors=SensorSnapshot(soil_moisture_pct=40, tank_level_pct=80, age_s=5))
    assert d.action == "skip" and not d.approved


def test_threshold_fallback_when_below_minimum_without_ml_requirement():
    d = run(prediction=PredictionSummary(available=False))
    assert d.approved and d.litres == 15  # 25 % of the per-event maximum
    assert any("conservative top-up" in r for r in d.reasons)


def test_ai_is_blocked_without_fresh_sensor_data():
    stale = run(sensors=SensorSnapshot(soil_moisture_pct=20, tank_level_pct=80, age_s=5000))
    assert stale.action == "blocked" and {"sensor_data_fresh", "soil_sensor"} <= failed(stale)
    none = run(sensors=SensorSnapshot())
    assert none.action == "blocked" and "sensor_data_fresh" in failed(none)


def test_ai_is_blocked_when_soil_sensor_is_faulty():
    d = run(device=DeviceState(assigned=True, online=True, reachable=True, soil_sensor_ok=False))
    assert d.action == "blocked" and "soil_sensor" in failed(d)


def test_ai_respects_minimum_interval():
    d = run(usage=UsageState(minutes_since_last_irrigation=20))
    assert d.action == "blocked" and failed(d) == {"min_interval"}
    assert run(usage=UsageState(minutes_since_last_irrigation=90)).approved


# ------------------------------------------------------------------ rain
def test_rain_forecast_defers_automatic_irrigation():
    weather = WeatherOutlook(available=True, rain_probability_24h_pct=80, rain_forecast_24h_mm=12)
    d = run(weather=weather)
    assert d.action == "defer" and not d.approved and "forecast" in d.summary


def test_rain_forecast_does_not_defer_when_soil_is_critically_dry():
    weather = WeatherOutlook(available=True, rain_probability_24h_pct=80, rain_forecast_24h_mm=12)
    d = run(weather=weather, sensors=SensorSnapshot(soil_moisture_pct=15, tank_level_pct=80, age_s=5))
    assert d.approved and any("critically low" in r for r in d.reasons)


def test_light_or_unlikely_rain_does_not_defer():
    assert run(weather=WeatherOutlook(True, 80, 1.0)).approved
    assert run(weather=WeatherOutlook(True, 30, 12.0)).approved


def test_rain_sensor_defers_automatic_but_only_warns_manual():
    raining = SensorSnapshot(soil_moisture_pct=25, tank_level_pct=80, rain_detected=True, age_s=5)
    assert run(sensors=raining).action == "defer"
    assert run("scheduled", sensors=raining, duration_s=120).action == "defer"
    manual = run("manual", sensors=raining, duration_s=120)
    assert manual.approved
    assert any(c.name == "rain_sensor" and not c.blocking for c in manual.checks)


# ------------------------------------------------------------------ hardware safety (all modes)
@pytest.mark.parametrize("trigger", ["manual", "scheduled", "ai_auto"])
def test_low_tank_blocks_every_mode(trigger):
    d = run(trigger, sensors=SensorSnapshot(soil_moisture_pct=20, tank_level_pct=8, age_s=5), duration_s=120)
    assert d.action == "blocked" and "tank_level" in failed(d)


@pytest.mark.parametrize("trigger", ["manual", "scheduled", "ai_auto"])
def test_emergency_stop_blocks_every_mode(trigger):
    d = run(trigger, device=DeviceState(assigned=True, online=True, reachable=True, estop_active=True),
            duration_s=120)
    assert d.action == "blocked" and "emergency_stop" in failed(d)


@pytest.mark.parametrize("trigger", ["manual", "scheduled", "ai_auto"])
def test_offline_or_missing_device_blocks_every_mode(trigger):
    offline = run(trigger, device=DeviceState(assigned=True, online=False, reachable=True), duration_s=120)
    assert "device_online" in failed(offline)
    unreachable = run(trigger, device=DeviceState(assigned=True, online=True, reachable=False), duration_s=120)
    assert "device_online" in failed(unreachable)
    missing = run(trigger, device=DeviceState(assigned=False), duration_s=120)
    assert "device_assigned" in failed(missing)


def test_running_irrigation_blocks_a_second_start():
    assert "no_active_irrigation" in failed(run("manual", usage=UsageState(irrigation_active=True), duration_s=60))
    busy = DeviceState(assigned=True, online=True, reachable=True, pump_on=True)
    assert "no_active_irrigation" in failed(run("manual", device=busy, duration_s=60))


def test_unknown_tank_level_blocks_automatic_modes_but_warns_manual():
    unknown = SensorSnapshot(soil_moisture_pct=20, tank_level_pct=None, age_s=5)
    assert "tank_level" in failed(run(sensors=unknown))
    manual = run("manual", sensors=unknown, duration_s=60)
    assert manual.approved and any(c.name == "tank_level" and not c.blocking for c in manual.checks)


# ------------------------------------------------------------------ limits
def test_ml_cannot_exceed_per_event_or_duration_limits():
    huge = PredictionSummary(available=True, irrigation_required=True, water_litres=5000, confidence="high")
    d = run(prediction=huge)
    assert d.approved and d.litres == 60 and d.duration_s == 563
    assert any("reduced" in r for r in d.reasons)

    tight = ZoneLimits(**{**LIMITS.__dict__, "max_duration_s": 60})
    d2 = run(prediction=huge, limits=tight)
    assert d2.duration_s == 60 and d2.litres == 8  # 60 s at 8 L/min


def test_daily_water_limit():
    d = run(usage=UsageState(litres_today=180))
    assert d.approved and d.litres == 20  # only 20 L left today
    blocked = run("manual", usage=UsageState(litres_today=200), duration_s=120)
    assert blocked.action == "blocked" and "daily_water_limit" in failed(blocked)


def test_manual_request_uses_duration_or_litres():
    by_time = run("manual", duration_s=150)
    assert by_time.approved and by_time.litres == 20 and by_time.duration_s == 150
    assert by_time.litres_cap == 23  # time is the primary stop; the volume cap has a 15 % margin
    by_volume = run("manual", litres=16)
    assert by_volume.approved and by_volume.litres == 16 and by_volume.litres_cap == 16
    assert by_volume.duration_s == 150  # 120 s expected + 25 % margin


def test_manual_start_does_not_need_fresh_sensor_data_but_reports_it():
    d = run("manual", sensors=SensorSnapshot(), duration_s=60)
    assert d.approved
    assert any(c.name == "sensor_data_fresh" and not c.passed and not c.blocking for c in d.checks)


def test_scheduled_run_skips_when_soil_is_already_wet():
    wet = SensorSnapshot(soil_moisture_pct=70, tank_level_pct=80, age_s=5)
    assert run("scheduled", sensors=wet, duration_s=120).action == "skip"
    assert run("scheduled", duration_s=120).approved


def test_unknown_trigger_is_rejected():
    with pytest.raises(ValueError):
        run("telepathy")
