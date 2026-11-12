"""Water-requirement inference: ML model (if a trained version is active) + ET baseline.

``WaterPredictor.predict`` always returns the FAO-56 baseline next to the model output and
states which source produced the recommendation. If no model can be loaded (never trained,
or pickled with incompatible library versions) the predictor falls back to the ET baseline
and says so – it never fabricates a model result.
"""
from __future__ import annotations

import logging
import math
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from ai_engine.data_processing.agronomy import CROPS, GROWTH_STAGES, SOILS
from ai_engine.data_processing.features import (
    EXPLANATION_GROUPS, FEATURE_LABELS, KEY_INPUTS, MODEL_FEATURES, RAW_FEATURES, engineer_features,
)
from ai_engine.inference.registry import ModelRegistry
from ai_engine.water_prediction.et_baseline import baseline_from_engineered

log = logging.getLogger(__name__)

UNITS = {
    "soil_moisture_pct": "%", "days_after_planting": "days", "temperature_c": "°C", "humidity_pct": "%",
    "wind_ms": "m/s", "solar_mj": "MJ/m²", "rain_last_72h_mm": "mm", "forecast_rain_24h_mm": "mm",
    "forecast_et0_mm": "mm", "days_since_irrigation": "days", "water_applied_7d_mm": "mm",
}


@dataclass
class WaterInputs:
    soil_type: str
    crop: str
    area_m2: float
    soil_moisture_pct: Optional[float] = None
    days_after_planting: Optional[int] = None
    temperature_c: Optional[float] = None
    tmax_c: Optional[float] = None
    tmin_c: Optional[float] = None
    humidity_pct: Optional[float] = None
    wind_ms: Optional[float] = None
    solar_mj: Optional[float] = None
    rain_last_24h_mm: Optional[float] = None
    rain_last_72h_mm: Optional[float] = None
    forecast_rain_24h_mm: Optional[float] = None
    forecast_rain_prob_pct: Optional[float] = None
    forecast_et0_mm: Optional[float] = None
    latitude: Optional[float] = None
    day_of_year: Optional[int] = None
    days_since_irrigation: Optional[float] = None
    last_irrigation_mm: Optional[float] = None
    water_applied_7d_mm: Optional[float] = None
    application_efficiency: float = 0.85
    flow_rate_lpm: float = 8.0

    def raw_features(self) -> dict:
        data = asdict(self)
        return {k: data.get(k) for k in RAW_FEATURES}


@dataclass
class WaterPrediction:
    source: str  # "ml_model" | "et_baseline"
    model_name: str
    model_version: str
    irrigation_required: bool
    probability_required: Optional[float]
    water_mm: float
    water_litres: float
    duration_s: int
    interval_low_litres: Optional[float]
    interval_high_litres: Optional[float]
    confidence: str
    confidence_notes: List[str]
    baseline_mm: Optional[float]
    baseline_litres: Optional[float]
    explanation: List[dict] = field(default_factory=list)
    data_quality: Dict[str, list] = field(default_factory=dict)
    agronomy: Dict[str, Optional[float]] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class WaterPredictor:
    def __init__(self, models_dir: Optional[Path] = None) -> None:
        self.registry = ModelRegistry(models_dir=models_dir)
        self._lock = threading.Lock()
        self._loaded_version: Optional[str] = None
        self._pipeline = None
        self._q_low = None
        self._q_high = None
        self.metadata: Optional[dict] = None
        self.load_error: Optional[str] = None

    # ------------------------------------------------------------------ loading
    def _ensure_loaded(self) -> None:
        version = self.registry.active_version
        with self._lock:
            if version == self._loaded_version and (self._pipeline is not None or self.load_error):
                return
            self._pipeline = self._q_low = self._q_high = None
            self.metadata = None
            self.load_error = None
            self._loaded_version = version
            if not version:
                self.load_error = ("No trained water model found. Run "
                                   "`python -m ai_engine.training.train_water_model`.")
                return
            directory = self.registry.version_dir(version)
            try:
                import joblib

                self.metadata = self.registry.metadata(version) or {}
                self._pipeline = joblib.load(directory / "model.joblib")
                if (directory / "quantile_low.joblib").exists():
                    self._q_low = joblib.load(directory / "quantile_low.joblib")
                    self._q_high = joblib.load(directory / "quantile_high.joblib")
                # Smoke test: a model pickled with other library versions may load but not predict.
                probe = engineer_features(pd.DataFrame([{"soil_type": "loam", "crop": "wheat",
                                                         "soil_moisture_pct": 40.0, "days_after_planting": 40,
                                                         "temperature_c": 25.0, "latitude": 26.0,
                                                         "day_of_year": 40}]))[MODEL_FEATURES]
                self._pipeline.predict(probe)
            except Exception as exc:  # incompatible pickle, missing file, ...
                self._pipeline = None
                self.load_error = (f"Model version {version} could not be loaded ({exc.__class__.__name__}: "
                                   f"{exc}). Retrain it in this environment with "
                                   "`python -m ai_engine.training.train_water_model`.")
                log.error(self.load_error)

    @property
    def available(self) -> bool:
        self._ensure_loaded()
        return self._pipeline is not None

    def status(self) -> dict:
        self._ensure_loaded()
        meta = self.metadata or {}
        return {
            "available": self._pipeline is not None,
            "active_version": self._loaded_version,
            "algorithm": meta.get("algorithm"),
            "model_type": meta.get("model_type"),
            "created_at": meta.get("created_at"),
            "load_error": self.load_error,
            "results": meta.get("results"),
            "interval": meta.get("interval"),
            "dataset": meta.get("dataset"),
            "limitations": meta.get("limitations"),
            "fast_mode": meta.get("fast_mode", False),
            "beats_et_baseline_on_validation": meta.get("beats_et_baseline_on_validation"),
            "permutation_importance": (meta.get("permutation_importance") or [])[:12],
            "versions": self.registry.versions(),
            "fallback": "FAO-56 ET baseline",
        }

    # ------------------------------------------------------------------ prediction
    def _expected_need(self, engineered: pd.DataFrame) -> np.ndarray:
        """Smooth score used for explanations: P(required) x amount."""
        transformed = self._pipeline[:-1].transform(engineered[MODEL_FEATURES])
        model = self._pipeline[-1]
        return model.predict_proba_required(transformed) * model.predict_amount(transformed)

    def _explain(self, raw: dict) -> List[dict]:
        reference = (self.metadata or {}).get("reference_values") or {}
        rows = [dict(raw)]
        groups = []
        for key, columns in EXPLANATION_GROUPS.items():
            if raw.get(key) is None or any(c not in reference for c in columns):
                continue
            variant = dict(raw)
            for c in columns:
                variant[c] = reference[c]
            rows.append(variant)
            groups.append(key)
        if not groups:
            return []
        scores = self._expected_need(engineer_features(pd.DataFrame(rows)))
        out = []
        for key, score in zip(groups, scores[1:]):
            contribution = float(scores[0] - score)
            if abs(contribution) < 0.2:
                continue
            out.append({
                "feature": key,
                "label": FEATURE_LABELS.get(key, key),
                "value": round(float(raw[key]), 2),
                "unit": UNITS.get(key, ""),
                "typical_value": round(float(reference[key]), 2),
                "contribution_mm": round(contribution, 2),
                "direction": "increases" if contribution > 0 else "decreases",
            })
        out.sort(key=lambda d: -abs(d["contribution_mm"]))
        return out[:6]

    @staticmethod
    def _baseline_explanation(agronomy: dict) -> List[dict]:
        items = []
        if agronomy.get("depletion_mm") is not None and agronomy.get("raw_mm") is not None:
            items.append({"feature": "soil_moisture_pct", "label": "Root-zone depletion",
                          "value": round(agronomy["depletion_mm"], 1), "unit": "mm",
                          "typical_value": round(agronomy["raw_mm"], 1), "contribution_mm": None,
                          "direction": "increases" if agronomy["depletion_mm"] > agronomy["raw_mm"] else "decreases"})
        if agronomy.get("etc_mm") is not None:
            items.append({"feature": "forecast_et0_mm", "label": "Crop evapotranspiration (ETc) today",
                          "value": round(agronomy["etc_mm"], 1), "unit": "mm", "typical_value": None,
                          "contribution_mm": round(agronomy["etc_mm"], 1), "direction": "increases"})
        if agronomy.get("effective_rain_mm"):
            items.append({"feature": "forecast_rain_24h_mm", "label": "Effective forecast rain",
                          "value": round(agronomy["effective_rain_mm"], 1), "unit": "mm", "typical_value": None,
                          "contribution_mm": -round(agronomy["effective_rain_mm"], 1), "direction": "decreases"})
        return items

    def predict(self, inputs: WaterInputs) -> WaterPrediction:
        self._ensure_loaded()
        raw = inputs.raw_features()
        engineered = engineer_features(pd.DataFrame([raw]))
        row = engineered.iloc[0]
        base = baseline_from_engineered(row)
        area = max(0.0, float(inputs.area_m2))
        eff = min(1.0, max(0.1, float(inputs.application_efficiency)))

        def litres(mm: Optional[float]) -> Optional[float]:
            return None if mm is None else round(mm * area / eff, 1)

        stage_idx = row.get("growth_stage_idx")
        agronomy = {
            "kc": base.kc, "etc_mm": base.etc_mm, "depletion_mm": base.depletion_mm, "raw_mm": base.raw_mm,
            "taw_mm": base.taw_mm, "effective_rain_mm": base.effective_rain_mm,
            "growth_stage": GROWTH_STAGES[int(stage_idx)] if stage_idx is not None and not pd.isna(stage_idx) else None,
            "et0_mm": float(row["forecast_et0_mm"]) if not pd.isna(row["forecast_et0_mm"])
            else (float(row["et0_hargreaves_mm"]) if not pd.isna(row["et0_hargreaves_mm"]) else None),
        }
        missing = [k for k in KEY_INPUTS if raw.get(k) is None or (isinstance(raw.get(k), float) and math.isnan(raw[k]))]
        notes: List[str] = []
        unknown = []
        if str(inputs.crop).lower() not in CROPS:
            unknown.append("crop")
        if str(inputs.soil_type).lower() not in SOILS:
            unknown.append("soil_type")
        if unknown:
            notes.append("Not in the agronomy tables: " + ", ".join(unknown) + ".")
        if missing:
            notes.append("Missing inputs: " + ", ".join(FEATURE_LABELS.get(m, m) for m in missing) + ".")

        if self._pipeline is None:
            mm = base.need_mm if base.usable else 0.0
            notes.insert(0, self.load_error or "ML model unavailable.")
            if not base.usable:
                notes.append("Soil moisture or crop age is unknown, so the ET baseline cannot estimate "
                             "the requirement.")
            total = litres(mm) or 0.0
            return WaterPrediction(
                source="et_baseline", model_name="FAO-56 ET baseline", model_version="fao56",
                irrigation_required=mm > 0, probability_required=None, water_mm=round(mm, 2),
                water_litres=total, duration_s=int(math.ceil(total / max(0.1, inputs.flow_rate_lpm) * 60.0)),
                interval_low_litres=None, interval_high_litres=None,
                confidence="medium" if base.usable and not missing else "low", confidence_notes=notes,
                baseline_mm=base.need_mm if base.usable else None,
                baseline_litres=litres(base.need_mm) if base.usable else None,
                explanation=self._baseline_explanation(agronomy),
                data_quality={"missing_inputs": missing, "out_of_range": [], "unknown": unknown},
                agronomy=agronomy,
            )

        transformed = self._pipeline[:-1].transform(engineered[MODEL_FEATURES])
        model = self._pipeline[-1]
        proba = float(model.predict_proba_required(transformed)[0])
        amount = float(model.predict_amount(transformed)[0])
        required = proba >= model.threshold
        mm = amount if required else 0.0

        low_l = high_l = None
        if required and self._q_low is not None:
            low = max(0.0, float(self._q_low.predict(engineered[MODEL_FEATURES])[0]))
            high = max(low, float(self._q_high.predict(engineered[MODEL_FEATURES])[0]))
            low, high = min(low, mm), max(high, mm)
            low_l, high_l = litres(low), litres(high)

        ranges = (self.metadata or {}).get("training_ranges") or {}
        out_of_range = [k for k, (lo, hi) in ranges.items()
                        if raw.get(k) is not None and not (lo - 1e-9 <= float(raw[k]) <= hi + 1e-9)]
        if out_of_range:
            notes.append("Outside the range seen in training: "
                         + ", ".join(FEATURE_LABELS.get(k, k) for k in out_of_range) + ".")
        margin = abs(proba - model.threshold)
        if "soil_moisture_pct" in missing or len(missing) >= 2 or out_of_range or unknown or margin < 0.10:
            confidence = "low"
            if margin < 0.10:
                notes.append(f"The decision is borderline (P(required) = {proba:.2f}, threshold "
                             f"{model.threshold:.2f}).")
        elif not missing and (proba >= 0.85 or proba <= 0.10):
            confidence = "high"
        else:
            confidence = "medium"
        notes.append("Model trained on simulated FAO-56 water-balance data; not yet field-validated.")

        total = litres(mm) or 0.0
        meta = self.metadata or {}
        return WaterPrediction(
            source="ml_model", model_name=str(meta.get("algorithm", "model")),
            model_version=str(self._loaded_version), irrigation_required=bool(required),
            probability_required=round(proba, 3), water_mm=round(mm, 2), water_litres=total,
            duration_s=int(math.ceil(total / max(0.1, inputs.flow_rate_lpm) * 60.0)),
            interval_low_litres=low_l, interval_high_litres=high_l, confidence=confidence,
            confidence_notes=notes, baseline_mm=base.need_mm if base.usable else None,
            baseline_litres=litres(base.need_mm) if base.usable else None,
            explanation=self._explain(raw),
            data_quality={"missing_inputs": missing, "out_of_range": out_of_range, "unknown": unknown},
            agronomy=agronomy,
        )


_default: Optional[WaterPredictor] = None


def get_predictor(models_dir: Optional[Path] = None) -> WaterPredictor:
    global _default
    if _default is None or (models_dir is not None and Path(models_dir) / "water_prediction" != _default.registry.root):
        _default = WaterPredictor(models_dir)
    return _default
