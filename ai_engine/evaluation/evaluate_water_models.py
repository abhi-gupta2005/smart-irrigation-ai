"""Independent re-evaluation of the ACTIVE water model on a freshly simulated dataset.

    python -m ai_engine.evaluation.evaluate_water_models --seasons 150 --seed 2027

The training report uses a held-out split of the training simulation (seed 42). This script
simulates new field-seasons with a different seed, so it is a second, independent check that
the model was not tuned to one particular random draw. Prints a table and writes
ai_engine/evaluation/reports/independent_evaluation.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib

from ai_engine.data_processing import dataset_generator
from ai_engine.data_processing.features import MODEL_FEATURES, RAW_FEATURES, TARGET, engineer_features
from ai_engine.evaluation import metrics
from ai_engine.inference.registry import ModelRegistry


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seasons", type=int, default=150)
    parser.add_argument("--seed", type=int, default=2027)
    parser.add_argument("--models-dir", type=Path, default=root / "models")
    parser.add_argument("--out", type=Path, default=root / "evaluation" / "reports" / "independent_evaluation.json")
    args = parser.parse_args()

    registry = ModelRegistry(models_dir=args.models_dir)
    version = registry.active_version
    if not version:
        raise SystemExit("No active model. Train one first: python -m ai_engine.training.train_water_model")
    pipeline = joblib.load(registry.version_dir(version) / "model.joblib")

    df = dataset_generator.generate_dataset(args.seasons, args.seed)
    features = engineer_features(df[RAW_FEATURES])
    y = df[TARGET].to_numpy(dtype=float)
    results = {
        "model": metrics.evaluate(y, pipeline.predict(features[MODEL_FEATURES])),
        "et_baseline": metrics.evaluate(y, features["baseline_need_mm"].fillna(0.0).to_numpy()),
    }
    report = {"model_version": version, "algorithm": (registry.metadata(version) or {}).get("algorithm"),
              "dataset": {"field_seasons": args.seasons, "seed": args.seed, "rows": int(len(df)),
                          "kind": "FAO-56 water-balance simulation (not field-measured)"},
              "results": results}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2))

    print(f"Model {version} ({report['algorithm']}) on {len(df):,} new simulated days (seed {args.seed})")
    print(f"{'':14s}{'MAE mm':>9s}{'RMSE mm':>9s}{'R2':>8s}{'Prec.':>8s}{'Recall':>8s}{'F1':>8s}{'Volume':>8s}")
    for name, r in results.items():
        print(f"{name:14s}{r['mae_mm']:9.2f}{r['rmse_mm']:9.2f}{r['r2']:8.3f}{r['precision']:8.3f}"
              f"{r['recall']:8.3f}{r['f1']:8.3f}{r['season_volume_ratio']:8.2f}")
    print(f"Written to {args.out}")


if __name__ == "__main__":
    main()
