"""Dataset generator, feature engineering, ET baseline, training pipeline and inference."""
import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from ai_engine.data_processing import dataset_generator, fao56
from ai_engine.data_processing.agronomy import get_crop, get_soil
from ai_engine.data_processing.features import MODEL_FEATURES, RAW_FEATURES, TARGET, engineer_features
from ai_engine.evaluation import metrics
from ai_engine.inference.registry import ModelRegistry
from ai_engine.inference.water_inference import WaterInputs, WaterPredictor
from ai_engine.training import train_water_model
from ai_engine.water_prediction.et_baseline import baseline_need, project_water_demand
from ai_engine.water_prediction.window import is_urgent, recommend_window

DRY = dict(soil_type="loam", crop="wheat", soil_moisture_pct=28.0, days_after_planting=60,
           temperature_c=24.0, tmax_c=30.0, tmin_c=14.0, humidity_pct=45.0, wind_ms=2.0, solar_mj=18.0,
           rain_last_24h_mm=0.0, rain_last_72h_mm=0.0, forecast_rain_24h_mm=0.0, forecast_rain_prob_pct=5.0,
           forecast_et0_mm=4.5, latitude=26.8, day_of_year=20, days_since_irrigation=9.0,
           last_irrigation_mm=40.0, water_applied_7d_mm=0.0)


@pytest.fixture(scope="module")
def small_dataset():
    return dataset_generator.generate_dataset(n_seasons=42, seed=7)


def test_dataset_generator_is_deterministic_and_plausible(small_dataset):
    again = dataset_generator.generate_dataset(n_seasons=42, seed=7)
    pd.testing.assert_frame_equal(small_dataset, again)
    df = small_dataset
    assert set(RAW_FEATURES + [TARGET, "season_id"]) <= set(df.columns)
    assert df["season_id"].nunique() == 42 and df["crop"].nunique() == 14
    assert df[TARGET].min() >= 0 and 0.03 < (df[TARGET] > 0).mean() < 0.6
    assert df["soil_moisture_pct"].dropna().between(0, 100).all()
    assert df["humidity_pct"].dropna().between(0, 100).all()
    assert 0.01 < df["soil_moisture_pct"].isna().mean() < 0.1  # sensor drop-outs are simulated
    assert not df[TARGET].isna().any()


def test_engineered_features_match_scalar_fao56(small_dataset):
    rows = small_dataset.dropna(subset=["soil_moisture_pct"]).sample(60, random_state=3)
    engineered = engineer_features(rows[RAW_FEATURES])
    assert list(engineered[MODEL_FEATURES].columns) == MODEL_FEATURES
    for (_, raw), (_, eng) in zip(rows.iterrows(), engineered.iterrows()):
        crop, soil, das = get_crop(raw.crop), get_soil(raw.soil_type), int(raw.days_after_planting)
        zr = fao56.root_depth_m(crop, das)
        assert eng.kc == pytest.approx(fao56.kc_for_day(crop, das))
        assert eng.raw_mm == pytest.approx(fao56.readily_available_water_mm(soil, crop, zr))
        assert eng.depletion_mm == pytest.approx(fao56.depletion_from_moisture_mm(raw.soil_moisture_pct, soil, zr))


def test_feature_engineering_tolerates_missing_and_unknown_inputs():
    frame = pd.DataFrame([{"soil_type": "loam", "crop": "wheat"}, {"soil_type": "moon dust", "crop": "kelp",
                                                                    "soil_moisture_pct": 40}])
    out = engineer_features(frame)
    assert out["n_missing"].tolist() == [6.0, 5.0]
    assert out["baseline_need_mm"].isna().all() and out["kc"].isna().all()


def test_et_baseline_rule():
    dry = baseline_need(DRY)
    assert dry.usable and dry.need_mm > dry.raw_mm > 0
    assert dry.need_mm == pytest.approx(dry.depletion_mm + dry.etc_mm, abs=0.01)  # refill to field capacity
    wet = baseline_need({**DRY, "soil_moisture_pct": 52.0})
    assert wet.need_mm == 0.0
    rain = baseline_need({**DRY, "forecast_rain_24h_mm": 300.0, "forecast_rain_prob_pct": 100.0})
    assert rain.need_mm == 0.0  # heavy rain expected -> no irrigation
    unknown = baseline_need({**DRY, "soil_moisture_pct": None})
    assert not unknown.usable and unknown.need_mm == 0.0


def test_water_demand_projection():
    days = [{"date": f"2026-11-{12 + i:02d}", "et0_mm": 4.0, "precipitation_mm": 0.0} for i in range(7)]
    plan = project_water_demand(crop_name="tomato", soil_type="sandy_loam", days_after_planting=60,
                                soil_moisture_pct=30.0, daily_forecast=days, latitude=26.8, area_m2=50,
                                application_efficiency=0.9)
    assert len(plan) == 7 and plan[0]["etc_mm"] == pytest.approx(4.0 * plan[0]["kc"], abs=0.02)
    assert sum(1 for d in plan if d["irrigation_mm"] > 0) >= 1
    first = next(d for d in plan if d["irrigation_mm"] > 0)
    assert first["litres"] == pytest.approx(first["irrigation_mm"] * 50 / 0.9, rel=0.001)
    wet = [{"date": "d", "et0_mm": 4.0, "precipitation_mm": 40.0, "precipitation_probability_pct": 100}] * 5
    rainy = project_water_demand(crop_name="tomato", soil_type="sandy_loam", days_after_planting=60,
                                 soil_moisture_pct=48.0, daily_forecast=wet, latitude=26.8, area_m2=50)
    assert all(d["irrigation_mm"] == 0 for d in rainy)
    no_et0 = project_water_demand(crop_name="tomato", soil_type="loam", days_after_planting=10,
                                  soil_moisture_pct=40, daily_forecast=[{"date": "d"}], latitude=None, area_m2=10)
    assert no_et0[0]["litres"] is None  # never invents a number without ET0


def test_metrics():
    y = np.array([0, 0, 10, 20])
    perfect = metrics.evaluate(y, y)
    assert perfect["mae_mm"] == 0 and perfect["f1"] == 1 and perfect["season_volume_ratio"] == 1
    half = metrics.evaluate(y, np.array([0, 5, 0, 20]))
    assert half["precision"] == 0.5 and half["recall"] == 0.5 and half["mae_mm"] == pytest.approx(3.75)
    threshold = metrics.best_probability_threshold(y, np.array([0.1, 0.4, 0.6, 0.9]), np.array([8, 8, 10, 20]))
    assert 0.45 <= threshold <= 0.6


@pytest.fixture(scope="module")
def trained(tmp_path_factory, small_dataset):
    root = tmp_path_factory.mktemp("water")
    data = root / "data.csv"
    small_dataset.to_csv(data, index=False)
    args = train_water_model.parse_args(["--data", str(data), "--models-dir", str(root / "models"),
                                         "--report-dir", str(root / "reports"), "--fast"])
    metadata = train_water_model.train(args)
    return root, metadata


def test_training_pipeline_writes_a_versioned_model_and_report(trained):
    root, metadata = trained
    registry = ModelRegistry(models_dir=root / "models")
    assert registry.active_version == metadata["version"] and metadata["version"].endswith("-fast")
    directory = registry.version_dir(metadata["version"])
    assert {p.name for p in directory.iterdir()} == {"model.joblib", "quantile_low.joblib",
                                                     "quantile_high.joblib", "metadata.json"}
    stored = json.loads((directory / "metadata.json").read_text())
    assert set(stored["results"]) == {"random_forest", "xgboost", "gradient_boosting", "et_baseline",
                                      "no_irrigation_reference"}
    for name, result in stored["results"].items():
        assert result["test"]["mae_mm"] >= 0 and 0 <= result["test"]["f1"] <= 1
    assert stored["results"]["no_irrigation_reference"]["test"]["f1"] == 0
    assert stored["algorithm"] in ("random_forest", "xgboost", "gradient_boosting")
    assert stored["dataset"]["train_rows"] + stored["dataset"]["validation_rows"] + stored["dataset"]["test_rows"] \
        == stored["dataset"]["rows_simulated"]
    assert "simulated" in stored["limitations"].lower()
    report = (root / "reports" / "water_model_report.md").read_text()
    assert "FAST MODE RUN" in report and "not** field-validated" in report
    assert (root / "reports" / "model_comparison.png").stat().st_size > 5000


def test_inference_with_trained_model(trained):
    root, metadata = trained
    predictor = WaterPredictor(root / "models")
    assert predictor.available and predictor.status()["active_version"] == metadata["version"]
    dry = predictor.predict(WaterInputs(area_m2=50, **DRY))
    assert dry.source == "ml_model" and dry.irrigation_required and dry.water_mm > 0
    assert dry.water_litres == pytest.approx(dry.water_mm * 50 / 0.85, rel=0.01)
    assert dry.interval_low_litres <= dry.water_litres <= dry.interval_high_litres
    assert dry.baseline_mm > 0 and dry.probability_required > 0.5
    assert dry.explanation and dry.explanation[0]["feature"] == "soil_moisture_pct"
    assert dry.agronomy["growth_stage"] == "mid_season"

    wet = predictor.predict(WaterInputs(area_m2=50, **{**DRY, "soil_moisture_pct": 53.0,
                                                       "days_since_irrigation": 1.0, "water_applied_7d_mm": 40.0}))
    assert not wet.irrigation_required and wet.water_litres == 0 and wet.interval_low_litres is None

    blind = predictor.predict(WaterInputs(area_m2=50, soil_type="loam", crop="wheat", latitude=26.8, day_of_year=20))
    assert blind.confidence == "low" and "soil_moisture_pct" in blind.data_quality["missing_inputs"]
    odd = predictor.predict(WaterInputs(area_m2=50, **{**DRY, "temperature_c": 70.0}))
    assert odd.confidence == "low" and "temperature_c" in odd.data_quality["out_of_range"]


def test_inference_falls_back_to_baseline_without_a_model(tmp_path):
    predictor = WaterPredictor(tmp_path)
    assert predictor.available is False
    result = predictor.predict(WaterInputs(area_m2=50, **DRY))
    assert result.source == "et_baseline" and result.model_version == "fao56"
    assert result.water_mm == result.baseline_mm > 0 and result.probability_required is None
    assert "No trained water model" in result.confidence_notes[0]

    (tmp_path / "water_prediction" / "v-broken").mkdir(parents=True)
    (tmp_path / "water_prediction" / "v-broken" / "model.joblib").write_bytes(b"not a pickle")
    ModelRegistry(models_dir=tmp_path).register("v-broken", {})
    broken = WaterPredictor(tmp_path)
    assert broken.available is False and "could not be loaded" in broken.load_error
    assert broken.predict(WaterInputs(area_m2=50, **DRY)).source == "et_baseline"


def test_registry_versions_and_rollback(tmp_path):
    registry = ModelRegistry(models_dir=tmp_path)
    assert registry.active_version is None and registry.versions() == []
    registry.register("v1", {"algorithm": "a"})
    registry.register("v2", {"algorithm": "b"})
    assert registry.active_version == "v2" and [v["version"] for v in registry.versions()] == ["v1", "v2"]
    registry.activate("v1")
    assert registry.active_version == "v1"
    with pytest.raises(KeyError):
        registry.activate("v9")


def test_irrigation_window():
    now = datetime(2026, 11, 11, 9, 0, tzinfo=timezone.utc)  # 14:30 in India

    def hour(offset, local_hour, prob=5, wind=1.5):
        return {"time": (now + timedelta(hours=offset)).isoformat(), "local_hour": local_hour,
                "precipitation_probability_pct": prob, "wind_ms": wind, "et0_mm": 0.05}

    hourly = [hour(1, 15), hour(3, 17, prob=80), hour(4, 18), hour(15, 5), hour(16, 6)]
    window = recommend_window(hourly, now, duration_s=600)
    assert window["start"] == now + timedelta(hours=4) and "Evening" in window["reason"]  # 17 h skipped: rain
    assert window["end"] - window["start"] == timedelta(minutes=30)
    assert recommend_window(hourly, now, 600, urgent=True)["start"] == now
    fallback = recommend_window([], now, 600, utc_offset_hours=5.5)
    assert (fallback["start"] + timedelta(hours=5.5)).hour == 6 and fallback["start"] > now
    assert is_urgent(95, 100) and not is_urgent(50, 100) and not is_urgent(None, 100)
