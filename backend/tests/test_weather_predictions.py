"""Weather integration (mocked Open-Meteo transport), ML prediction and the AI-assisted cycle."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.config.settings import get_settings
from app.models import MLPrediction, Notification, WeatherRecord
from app.services import prediction_service, weather_service

from .conftest import Rig, make_farm, make_field, make_zone

API = "/api/v1"


def open_meteo_response(now: datetime, rain_mm_per_hour: float = 0.0, probability: float = 5.0) -> dict:
    """A response in the documented Open-Meteo forecast format (timezone=auto, past_days=3)."""
    offset = 19800  # Asia/Kolkata
    local_now = (now + timedelta(seconds=offset)).replace(tzinfo=None)
    start = (local_now - timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)
    hours = [start + timedelta(hours=i) for i in range(24 * 10)]
    days = [start.date() + timedelta(days=i) for i in range(10)]
    future = [h > local_now for h in hours]
    return {
        "latitude": 26.85, "longitude": 80.95, "timezone": "Asia/Kolkata", "utc_offset_seconds": offset,
        "elevation": 123.0,
        "current": {"time": local_now.strftime("%Y-%m-%dT%H:%M"), "interval": 900, "temperature_2m": 27.4,
                    "relative_humidity_2m": 52, "precipitation": 0.0, "weather_code": 2, "wind_speed_10m": 2.6},
        "hourly": {
            "time": [h.strftime("%Y-%m-%dT%H:%M") for h in hours],
            "temperature_2m": [22 + 6 * ((h.hour - 6) % 24 < 12) for h in hours],
            "relative_humidity_2m": [55.0] * len(hours),
            "precipitation_probability": [probability if f else 0 for f in future],
            "precipitation": [rain_mm_per_hour if f else 0.0 for f in future],
            "wind_speed_10m": [2.5] * len(hours),
            "et0_fao_evapotranspiration": [0.3 if 8 <= h.hour <= 17 else 0.02 for h in hours],
        },
        "daily": {
            "time": [d.isoformat() for d in days],
            "temperature_2m_max": [31.0] * 10, "temperature_2m_min": [17.0] * 10,
            "precipitation_sum": [0.0, 4.0, 1.0] + [rain_mm_per_hour * 24] * 7,
            "precipitation_probability_max": [0, 0, 0] + [probability] * 7,
            "et0_fao_evapotranspiration": [4.2] * 10, "shortwave_radiation_sum": [18.5] * 10,
            "wind_speed_10m_max": [4.0] * 10,
        },
    }


@pytest.fixture
def weather_ok():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=open_meteo_response(datetime.now(timezone.utc)))

    weather_service.set_transport(httpx.MockTransport(handler))
    return calls


def test_parse_open_meteo():
    now = datetime(2026, 11, 11, 6, 0, tzinfo=timezone.utc)
    parsed = weather_service.parse_open_meteo(open_meteo_response(now, rain_mm_per_hour=0.5, probability=70), now)
    assert parsed.timezone == "Asia/Kolkata" and parsed.temperature_c == 27.4 and parsed.humidity_pct == 52
    assert parsed.rain_probability_24h_pct == 70
    assert 11.0 <= parsed.rain_forecast_24h_mm <= 12.5  # ~24 h at 0.5 mm/h
    assert parsed.et0_today_mm == 4.2
    assert sum(d["is_past"] for d in parsed.daily) == 3 and sum(d["is_today"] for d in parsed.daily) == 1
    assert parsed.daily[0]["rh_mean_pct"] == 55.0
    first = parsed.hourly[0]
    assert first["time"].endswith("+00:00") and 0 <= first["local_hour"] <= 23
    assert len(parsed.hourly) <= 50  # only the next 48 h are kept

    with pytest.raises(Exception):
        weather_service.parse_open_meteo({"error": True, "reason": "bad request"})


def test_weather_endpoint_caches_and_reports_stale_data(client, auth, db, weather_ok):
    farm = make_farm(client, auth)
    first = client.get(f"{API}/farms/{farm['id']}/weather", headers=auth).json()
    assert first["available"] and first["stale"] is False and first["source"] == "open-meteo"
    assert first["description"] == "Partly cloudy" and len(first["daily"]) == 10
    request = weather_ok[0]
    assert request.url.params["latitude"] == "26.85" and request.url.params["timezone"] == "auto"
    assert "et0_fao_evapotranspiration" in request.url.params["daily"]

    client.get(f"{API}/farms/{farm['id']}/weather", headers=auth)
    assert len(weather_ok) == 1  # served from the cache
    client.get(f"{API}/farms/{farm['id']}/weather?refresh=true", headers=auth)
    assert len(weather_ok) == 2

    def down(request):
        raise httpx.ConnectTimeout("down", request=request)

    weather_service.set_transport(httpx.MockTransport(down))
    stale = client.get(f"{API}/farms/{farm['id']}/weather?refresh=true", headers=auth).json()
    assert stale["available"] and stale["stale"] is True and "unreachable" in stale["error"]
    assert db.scalar(select(WeatherRecord)) is not None
    history = client.get(f"{API}/farms/{farm['id']}/weather/history", headers=auth).json()
    assert len(history) == 2


def test_weather_without_location_or_service(client, auth):
    farm = make_farm(client, auth, with_location=False)
    body = client.get(f"{API}/farms/{farm['id']}/weather", headers=auth).json()
    assert body["available"] is False and "location" in body["error"].lower()
    located = make_farm(client, auth, name="Second")
    body = client.get(f"{API}/farms/{located['id']}/weather", headers=auth).json()  # network disabled
    assert body["available"] is False and "unreachable" in body["error"]


def test_rain_forecast_notification(client, auth, db):
    def rainy(request):
        return httpx.Response(200, json=open_meteo_response(datetime.now(timezone.utc), 0.6, 85))

    weather_service.set_transport(httpx.MockTransport(rainy))
    farm = make_farm(client, auth)
    client.get(f"{API}/farms/{farm['id']}/weather", headers=auth)
    alert = db.scalar(select(Notification).where(Notification.type == "rain_forecast"))
    assert alert is not None and "85" in alert.message


# ---------------------------------------------------------------------- predictions
def test_prediction_for_dry_soil_uses_the_trained_model(client, auth, weather_ok):
    rig = Rig(client, auth)
    rig.sim.inject(soil_moisture=24.0)
    rig.tick()
    response = client.post(f"{API}/predictions/zones/{rig.zone['id']}", headers=auth)
    assert response.status_code == 201, response.text
    p = response.json()
    assert p["data_quality"]["source"] == "ml_model" and p["model_name"] in ("xgboost", "random_forest", "gradient_boosting")
    assert p["irrigation_required"] is True and p["water_litres"] > 0 and p["water_mm"] > 0
    assert p["interval_low_litres"] <= p["water_litres"] <= p["interval_high_litres"]
    assert p["baseline_litres"] is not None and p["confidence"] in ("low", "medium", "high")
    assert p["window_start"] and p["data_quality"]["window_reason"]
    assert p["explanation"] and p["explanation"][0]["feature"] == "soil_moisture_pct"
    assert p["explanation"][0]["direction"] == "increases"
    assert p["features"]["soil_moisture_pct"] < 26 and p["features"]["crop"] == "wheat"
    assert p["features"]["forecast_et0_mm"] == 4.2 and p["features"]["rain_last_72h_mm"] == 5.0
    assert p["data_quality"]["uses_simulated_sensor_data"] is True
    assert len(p["forecast"]) == 7 and all("litres" in day for day in p["forecast"])
    assert any("simulated FAO-56" in note for note in p["data_quality"]["confidence_notes"])

    listed = client.get(f"{API}/predictions?zone_id={rig.zone['id']}", headers=auth).json()
    assert [x["id"] for x in listed] == [p["id"]]  # logged
    assert client.get(f"{API}/predictions/{p['id']}", headers=auth).json()["id"] == p["id"]


def test_prediction_for_wet_soil_requires_no_irrigation(client, auth, weather_ok):
    rig = Rig(client, auth)
    rig.sim.inject(soil_moisture=53.0)
    rig.tick()
    p = client.post(f"{API}/predictions/zones/{rig.zone['id']}", headers=auth).json()
    assert p["irrigation_required"] is False and p["water_litres"] == 0 and p["window_start"] is None


def test_prediction_without_sensor_or_weather_is_low_confidence(client, auth):
    farm = make_farm(client, auth)
    field = make_field(client, auth, farm["id"])
    from .conftest import make_crop_record

    make_crop_record(client, auth, field["id"])
    zone = make_zone(client, auth, field["id"])
    p = client.post(f"{API}/predictions/zones/{zone['id']}", headers=auth).json()
    assert p["confidence"] == "low"
    assert "soil_moisture_pct" in p["data_quality"]["missing_inputs"]
    assert p["data_quality"]["weather_error"]


def test_prediction_requires_a_crop(client, auth):
    farm = make_farm(client, auth)
    field = make_field(client, auth, farm["id"])
    zone = make_zone(client, auth, field["id"])
    response = client.post(f"{API}/predictions/zones/{zone['id']}", headers=auth)
    assert response.status_code == 400 and response.json()["code"] == "no_crop"


def test_model_info_reports_real_training_metrics(client, auth):
    info = client.get(f"{API}/predictions/models", headers=auth).json()
    assert info["available"] is True and info["active_version"].startswith("v")
    assert set(info["results"]) >= {"random_forest", "xgboost", "gradient_boosting", "et_baseline"}
    assert info["results"]["et_baseline"]["test"]["mae_mm"] > 0
    assert "simulated" in info["limitations"].lower()
    assert info["dataset"]["kind"].startswith("FAO-56")


def test_falls_back_to_et_baseline_when_no_model_is_available(client, auth, tmp_path, monkeypatch, weather_ok):
    monkeypatch.setattr(get_settings(), "model_dir", str(tmp_path))
    rig = Rig(client, auth)
    rig.sim.inject(soil_moisture=24.0)
    rig.tick()
    p = client.post(f"{API}/predictions/zones/{rig.zone['id']}", headers=auth).json()
    assert p["data_quality"]["source"] == "et_baseline" and p["model_name"] == "FAO-56 ET baseline"
    assert p["irrigation_required"] is True and p["water_litres"] == p["baseline_litres"]
    assert "No trained water model" in p["data_quality"]["confidence_notes"][0]
    status = client.get(f"{API}/system/status").json()
    assert status["models"]["water_prediction"]["available"] is False
    monkeypatch.undo()
    prediction_service.predictor()  # restore the default predictor for later tests


# ---------------------------------------------------------------------- AI-assisted cycle
def test_ai_cycle_irrigates_dry_zone_within_limits(client, auth, db, weather_ok):
    rig = Rig(client, auth)
    rig.sim.inject(soil_moisture=22.0)
    rig.tick()
    dry_run = client.post(f"{API}/irrigation/zones/{rig.zone['id']}/evaluate", headers=auth).json()
    assert dry_run["executed"] is False and dry_run["decision"]["approved"] and dry_run["event"] is None

    result = client.post(f"{API}/irrigation/zones/{rig.zone['id']}/run-ai", headers=auth).json()
    decision = result["decision"]
    assert decision["approved"] and decision["trigger"] == "ai_auto"
    assert decision["litres"] <= 60  # the zone's per-event limit, far below the model's requirement
    assert result["prediction"]["water_litres"] > decision["litres"]
    assert any("reduced" in reason for reason in decision["reasons"])
    assert result["event"]["prediction_id"] == result["prediction"]["id"]
    rig.tick()
    assert rig.sim.pump is True

    stored = db.get(MLPrediction, __import__("uuid").UUID(result["prediction"]["id"]))
    assert stored.data_quality["decision"]["action"] == "irrigate"
    assert db.scalar(select(Notification).where(Notification.type == "prediction_available")) is not None


def test_ai_cycle_skips_wet_zone_and_defers_for_rain(client, auth, db):
    def rainy(request):
        return httpx.Response(200, json=open_meteo_response(datetime.now(timezone.utc), 0.8, 90))

    weather_service.set_transport(httpx.MockTransport(rainy))
    rig = Rig(client, auth)
    rig.sim.inject(soil_moisture=28.0)  # below the minimum but not critically low
    rig.tick()
    deferred = client.post(f"{API}/irrigation/zones/{rig.zone['id']}/run-ai", headers=auth).json()
    assert deferred["decision"]["action"] == "defer" and deferred["event"] is None
    rig.tick()
    assert rig.sim.pump is False
    assert db.scalar(select(Notification).where(Notification.type == "irrigation_blocked")) is not None

    rig.sim.inject(soil_moisture=70.0)
    rig.tick()
    skipped = client.post(f"{API}/irrigation/zones/{rig.zone['id']}/run-ai", headers=auth).json()
    assert skipped["decision"]["action"] == "skip"


def test_ai_worker_only_touches_zones_in_ai_mode(client, auth, db, weather_ok):
    from app.services import irrigation_service

    rig = Rig(client, auth)
    rig.sim.inject(soil_moisture=20.0)
    rig.tick()
    assert irrigation_service.run_all_ai_zones(db) == 0  # zone is in manual mode
    client.put(f"{API}/irrigation/zones/{rig.zone['id']}/mode", headers=auth, json={"mode": "ai_auto"})
    db.expire_all()
    assert irrigation_service.run_all_ai_zones(db) == 1
    rig.tick()
    assert rig.sim.pump is True and rig.state()["active_event"]["trigger"] == "ai_auto"
