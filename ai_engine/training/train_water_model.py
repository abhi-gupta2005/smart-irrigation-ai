"""Train, compare and version the water-requirement models.

    python -m ai_engine.training.train_water_model               # full run (a few minutes on a laptop)
    python -m ai_engine.training.train_water_model --fast        # smaller models, for smoke tests
    python -m ai_engine.training.train_water_model --extra-data logs.csv   # add logged field data

Pipeline
--------
1. Load (or generate) the dataset                       ai_engine/data/water_training.csv
2. Feature engineering (FAO-56 derived features)        data_processing/features.py
3. Group split 70/15/15 by field-season                 no day of a season leaks across splits
4. Fit Random Forest, XGBoost and Gradient Boosting     each as a two-stage hurdle model
                                                        (classifier: needed? + regressor: how much?)
                                                        with a small validation-based config search
5. Tune the decision threshold on P(required)           on the validation split only
6. Report every model + the ET baseline on the TEST split (never used for any choice)
7. Fit 10 % / 90 % quantile models for the amount, measure interval coverage
8. Save the best model as a new registry version + write the evaluation report

All numbers in the report are produced by this script; nothing is hard-coded.
"""
from __future__ import annotations

import argparse
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import joblib
import numpy as np
import pandas as pd
import sklearn
import xgboost
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    GradientBoostingClassifier, GradientBoostingRegressor, HistGradientBoostingRegressor,
    RandomForestClassifier, RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBClassifier, XGBRegressor

from ai_engine.data_processing import dataset_generator
from ai_engine.data_processing.features import (
    GROUP, MODEL_CATEGORICAL, MODEL_FEATURES, MODEL_NUMERIC, RAW_FEATURES, RAW_NUMERIC, TARGET,
    engineer_features,
)
from ai_engine.evaluation import metrics as M
from ai_engine.evaluation.report import write_report
from ai_engine.inference.registry import ModelRegistry
from ai_engine.water_prediction.hurdle import HurdleRegressor

SEED = 42


def make_preprocessor() -> ColumnTransformer:
    return ColumnTransformer(
        [
            ("num", SimpleImputer(strategy="median"), MODEL_NUMERIC),
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), MODEL_CATEGORICAL),
        ],
        verbose_feature_names_out=False,
    )


def candidate_models(fast: bool) -> Dict[str, List[dict]]:
    if fast:
        return {
            "random_forest": [dict(n_estimators=40, min_samples_leaf=5, max_features=0.5)],
            "xgboost": [dict(n_estimators=150, max_depth=5, learning_rate=0.1)],
            "gradient_boosting": [dict(n_estimators=40, max_depth=3, learning_rate=0.2)],
        }
    return {
        "random_forest": [
            dict(n_estimators=150, min_samples_leaf=2, max_features=0.5),
            dict(n_estimators=150, min_samples_leaf=5, max_features=0.7),
        ],
        "xgboost": [
            dict(n_estimators=800, max_depth=5, learning_rate=0.05),
            dict(n_estimators=800, max_depth=7, learning_rate=0.05),
        ],
        "gradient_boosting": [
            dict(n_estimators=150, max_depth=4, learning_rate=0.1),
            dict(n_estimators=150, max_depth=5, learning_rate=0.1),
        ],
    }


def fit_hurdle(name: str, params: dict, Xt_train, y_train, Xt_val, y_val) -> HurdleRegressor:
    """Fit the classifier on all rows and the regressor on irrigation days only."""
    pos, vpos = y_train > 0, y_val > 0
    if name == "random_forest":
        clf = RandomForestClassifier(random_state=SEED, n_jobs=-1, **params)
        reg = RandomForestRegressor(random_state=SEED, n_jobs=-1, **params)
    elif name == "xgboost":
        common = dict(random_state=SEED, n_jobs=-1, tree_method="hist", subsample=0.8, colsample_bytree=0.8,
                      min_child_weight=3, early_stopping_rounds=50, **params)
        clf = XGBClassifier(objective="binary:logistic", eval_metric="logloss", **common)
        reg = XGBRegressor(objective="reg:squarederror", **common)
        clf.fit(Xt_train, pos.astype(int), eval_set=[(Xt_val, vpos.astype(int))], verbose=False)
        reg.fit(Xt_train[pos], y_train[pos], eval_set=[(Xt_val[vpos], y_val[vpos])], verbose=False)
        return HurdleRegressor(clf, reg)
    elif name == "gradient_boosting":
        clf = GradientBoostingClassifier(random_state=SEED, subsample=0.8, min_samples_leaf=5, **params)
        reg = GradientBoostingRegressor(random_state=SEED, subsample=0.8, min_samples_leaf=5, **params)
    else:
        raise KeyError(name)
    clf.fit(Xt_train, pos.astype(int))
    reg.fit(Xt_train[pos], y_train[pos])
    return HurdleRegressor(clf, reg)


def split_by_group(df: pd.DataFrame):
    groups = df[GROUP].to_numpy()
    outer = GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=SEED)
    train_idx, rest_idx = next(outer.split(df, groups=groups))
    inner = GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=SEED)
    val_rel, test_rel = next(inner.split(df.iloc[rest_idx], groups=groups[rest_idx]))
    return train_idx, rest_idx[val_rel], rest_idx[test_rel]


def load_dataset(path: Path, seasons: int, extra: Optional[Path]) -> tuple[pd.DataFrame, dict]:
    if path.exists():
        df = pd.read_csv(path)
        source = f"{path.name} (existing file)"
    else:
        df = dataset_generator.generate_dataset(seasons, SEED)
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False)
        source = f"generated ({seasons} field-seasons, seed {SEED})"
    info = {
        "source": source, "kind": "FAO-56 water-balance simulation (not field-measured)",
        "generator_version": dataset_generator.GENERATOR_VERSION, "rows_simulated": int(len(df)),
        "field_seasons": int(df[GROUP].nunique()), "rows_logged_field_data": 0,
    }
    if extra is not None and extra.exists():
        logged = pd.read_csv(extra)
        missing = [c for c in [TARGET, "soil_type", "crop"] if c not in logged.columns]
        if missing:
            raise SystemExit(f"--extra-data is missing required columns: {missing}")
        if GROUP not in logged.columns:
            logged[GROUP] = "logged-" + logged.get("zone_id", pd.Series(["zone"] * len(logged))).astype(str)
        df = pd.concat([df, logged], ignore_index=True)
        info["rows_logged_field_data"] = int(len(logged))
    return df, info


def train(args: argparse.Namespace) -> dict:
    started = time.time()
    df, dataset_info = load_dataset(args.data, args.seasons, args.extra_data)
    features = engineer_features(df[[c for c in RAW_FEATURES if c in df.columns]])
    y = df[TARGET].to_numpy(dtype=float)
    train_idx, val_idx, test_idx = split_by_group(df)
    X_train, X_val, X_test = (features.iloc[i][MODEL_FEATURES] for i in (train_idx, val_idx, test_idx))
    y_train, y_val, y_test = y[train_idx], y[val_idx], y[test_idx]
    dataset_info.update(train_rows=int(len(train_idx)), validation_rows=int(len(val_idx)),
                        test_rows=int(len(test_idx)),
                        share_irrigation_days=float((y > 0).mean()),
                        mean_need_on_irrigation_days_mm=float(y[y > 0].mean()))
    print(f"Dataset: {len(df):,} rows | train {len(train_idx):,} / val {len(val_idx):,} / test {len(test_idx):,}")

    pre = make_preprocessor().fit(X_train)
    Xt_train, Xt_val = pre.transform(X_train), pre.transform(X_val)

    results: Dict[str, dict] = {}
    fitted: Dict[str, Pipeline] = {}
    for name, grid in candidate_models(args.fast).items():
        best = None
        for params in grid:
            t0 = time.time()
            model = fit_hurdle(name, params, Xt_train, y_train, Xt_val, y_val)
            proba, amount = model.predict_proba_required(Xt_val), model.predict_amount(Xt_val)
            model.threshold = M.best_probability_threshold(y_val, proba, amount)
            val_metrics = M.evaluate(y_val, model.predict(Xt_val))
            print(f"  {name:18s} {params}  val MAE {val_metrics['mae_mm']:.3f} mm  F1 {val_metrics['f1']:.3f}"
                  f"  ({time.time() - t0:.0f}s)")
            if best is None or val_metrics["mae_mm"] < best["val"]["mae_mm"]:
                best = dict(model=model, params=params, val=val_metrics, fit_seconds=round(time.time() - t0, 1))
        pipeline = Pipeline([("pre", pre), ("model", best["model"])])
        fitted[name] = pipeline
        results[name] = {
            "params": best["params"], "fit_seconds": best["fit_seconds"],
            "probability_threshold": best["model"].threshold,
            "validation": best["val"], "test": M.evaluate(y_test, pipeline.predict(X_test)),
        }

    # ET baseline: the classical FAO-56 rule, evaluated on exactly the same test rows.
    base_val = features.iloc[val_idx]["baseline_need_mm"].fillna(0.0).to_numpy()
    base_test = features.iloc[test_idx]["baseline_need_mm"].fillna(0.0).to_numpy()
    results["et_baseline"] = {
        "params": {"method": "FAO-56 Kc x ET0 water balance, refill at RAW"},
        "validation": M.evaluate(y_val, base_val), "test": M.evaluate(y_test, base_test), "fit_seconds": 0.0,
    }
    results["no_irrigation_reference"] = {
        "params": {"method": "always predict 0 mm (sanity reference)"},
        "validation": M.evaluate(y_val, np.zeros_like(y_val)),
        "test": M.evaluate(y_test, np.zeros_like(y_test)), "fit_seconds": 0.0,
    }

    ml_names = [n for n in results if n in fitted]
    best_name = min(ml_names, key=lambda n: results[n]["validation"]["mae_mm"])  # chosen on validation
    best_pipeline = fitted[best_name]
    beats_baseline = results[best_name]["validation"]["mae_mm"] < results["et_baseline"]["validation"]["mae_mm"]
    print(f"Selected model (lowest validation MAE): {best_name}  | beats ET baseline on validation: {beats_baseline}")

    # Prediction intervals for the amount: 10 % and 90 % conditional quantiles (irrigation days).
    q_iter = 80 if args.fast else 300
    pos = y_train > 0
    quantile_models = {}
    for label, q in (("low", 0.10), ("high", 0.90)):
        qm = HistGradientBoostingRegressor(loss="quantile", quantile=q, max_iter=q_iter, learning_rate=0.08,
                                           random_state=SEED)
        quantile_models[label] = Pipeline([("pre", pre), ("model", qm.fit(Xt_train[pos], y_train[pos]))])
    mask = y_test > 0
    low = np.clip(quantile_models["low"].predict(X_test[mask]), 0, None)
    high = np.maximum(low, quantile_models["high"].predict(X_test[mask]))
    interval = {
        "nominal_coverage": 0.80,
        "test_coverage_on_irrigation_days": float(np.mean((y_test[mask] >= low) & (y_test[mask] <= high))),
        "mean_width_on_irrigation_days_mm": float(np.mean(high - low)),
    }

    # Global importance of the selected model (permutation on a test sample, engineered features).
    rng = np.random.default_rng(SEED)
    sample = rng.choice(len(X_test), size=min(len(X_test), 2000 if args.fast else 6000), replace=False)
    perm = permutation_importance(best_pipeline, X_test.iloc[sample], y_test[sample], n_repeats=3,
                                  random_state=SEED, scoring="neg_mean_absolute_error", n_jobs=1)
    importance = sorted(
        ({"feature": f, "mae_increase_mm": float(v)} for f, v in zip(MODEL_FEATURES, perm.importances_mean)),
        key=lambda d: -d["mae_increase_mm"],
    )

    # Reference values for local explanations + training ranges for out-of-distribution checks.
    train_raw = df.iloc[train_idx]
    reference = {c: float(train_raw[c].median()) for c in RAW_NUMERIC if c in train_raw}
    ranges = {c: [float(train_raw[c].quantile(0.001)), float(train_raw[c].quantile(0.999))]
              for c in RAW_NUMERIC if c in train_raw}

    version = datetime.now(timezone.utc).strftime("v%Y%m%d-%H%M%S") + ("-fast" if args.fast else "")
    registry = ModelRegistry(models_dir=args.models_dir)
    out_dir = registry.version_dir(version)
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(best_pipeline, out_dir / "model.joblib", compress=3)
    joblib.dump(quantile_models["low"], out_dir / "quantile_low.joblib", compress=3)
    joblib.dump(quantile_models["high"], out_dir / "quantile_high.joblib", compress=3)

    predictions_sample = pd.DataFrame({
        "actual_mm": y_test[sample], "predicted_mm": best_pipeline.predict(X_test.iloc[sample]),
        "baseline_mm": base_test[sample],
    })
    metadata = {
        "version": version,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "algorithm": best_name,
        "model_type": "two-stage hurdle model (classifier + regressor on irrigation days)",
        "selection_rule": "lowest validation MAE among random_forest, xgboost, gradient_boosting",
        "beats_et_baseline_on_validation": bool(beats_baseline),
        "target": "net irrigation depth for the coming day (mm); litres = mm x area_m2 / efficiency",
        "probability_threshold": results[best_name]["probability_threshold"],
        "results": results,
        "interval": interval,
        "permutation_importance": importance,
        "reference_values": reference,
        "training_ranges": ranges,
        "raw_features": RAW_FEATURES,
        "model_features": MODEL_FEATURES,
        "dataset": dataset_info,
        "fast_mode": bool(args.fast),
        "libraries": {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
                      "xgboost": xgboost.__version__, "numpy": np.__version__, "pandas": pd.__version__},
        "training_seconds": round(time.time() - started, 1),
        "limitations": "Trained on simulated FAO-56 water-balance data. Metrics describe performance on "
                       "that simulation, not field-validated accuracy.",
    }
    (out_dir / "metadata.json").write_text(json.dumps(metadata, indent=2))
    registry.register(version, {
        "created_at": metadata["created_at"], "algorithm": best_name,
        "test_mae_mm": results[best_name]["test"]["mae_mm"], "test_f1": results[best_name]["test"]["f1"],
        "fast_mode": bool(args.fast),
    }, activate=not args.no_activate)

    if not args.no_report:
        write_report(metadata, predictions_sample, args.report_dir)
    print(f"Saved {best_name} as {version} in {out_dir}  ({metadata['training_seconds']:.0f}s total)")
    return metadata


def parse_args(argv=None) -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    p = argparse.ArgumentParser(description="Train and compare the water-requirement models")
    p.add_argument("--data", type=Path, default=dataset_generator.DEFAULT_PATH)
    p.add_argument("--seasons", type=int, default=600, help="field-seasons to simulate if --data is missing")
    p.add_argument("--extra-data", type=Path, default=None, help="CSV of logged field data to append")
    p.add_argument("--models-dir", type=Path, default=root / "models")
    p.add_argument("--report-dir", type=Path, default=root / "evaluation" / "reports")
    p.add_argument("--fast", action="store_true", help="small models for smoke tests (NOT for reporting)")
    p.add_argument("--no-activate", action="store_true", help="register the version without serving it")
    p.add_argument("--no-report", action="store_true")
    return p.parse_args(argv)


if __name__ == "__main__":
    train(parse_args())
