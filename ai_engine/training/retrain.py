"""Retrain the water model, optionally adding logged field data.

    # 1. export the prediction / irrigation log of a running installation
    python backend/scripts/export_training_data.py --out ai_engine/data/field_log.csv

    # 2. retrain on simulation + field rows; the new version becomes active only if --activate is given
    python -m ai_engine.training.retrain --field-data ai_engine/data/field_log.csv --activate

Without --field-data this simply repeats the standard training run (useful after upgrading
scikit-learn / xgboost, because pickled models are tied to the library versions).

The field-data CSV needs the raw feature columns (see data_processing/features.RAW_FEATURES) and a
label column ``irrigation_need_mm``. The export script derives that label from what actually
happened after each irrigation; read its docstring – the labelling rule is a heuristic and
should be reviewed before trusting a retrained model.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from ai_engine.training import train_water_model


def main() -> None:
    parser = argparse.ArgumentParser(description="Retrain the water-requirement model")
    parser.add_argument("--field-data", type=Path, default=None)
    parser.add_argument("--activate", action="store_true",
                        help="serve the new version immediately (default: register only, keep the current one)")
    parser.add_argument("--fast", action="store_true")
    args = parser.parse_args()
    argv = []
    if args.field_data:
        argv += ["--extra-data", str(args.field_data)]
    if not args.activate:
        argv.append("--no-activate")
    if args.fast:
        argv.append("--fast")
    metadata = train_water_model.train(train_water_model.parse_args(argv))
    if not args.activate:
        print(f"Version {metadata['version']} was registered but NOT activated. Compare its report with the "
              "current model, then activate it with:\n"
              f"  python -c \"from ai_engine.inference.registry import ModelRegistry; "
              f"ModelRegistry().activate('{metadata['version']}')\"")


if __name__ == "__main__":
    main()
