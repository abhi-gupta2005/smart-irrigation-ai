"""Evaluate the active crop-identification model on a labelled test folder.

    python -m ai_engine.evaluation.evaluate_crop_classifier --data-dir path/to/test_images

The folder uses the same layout as the training data (one sub-folder per class, names must
match the training classes). Prints accuracy and per-class precision / recall and writes
ai_engine/evaluation/reports/crop_classifier_evaluation.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from ai_engine.crop_identification.classifier import CropIdentifier

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--models-dir", type=Path, default=root / "models")
    parser.add_argument("--out", type=Path,
                        default=root / "evaluation" / "reports" / "crop_classifier_evaluation.json")
    args = parser.parse_args()

    identifier = CropIdentifier(args.models_dir)
    status = identifier.status()
    if not status["available"]:
        raise SystemExit(status["message"])
    classes = status["classes"]
    index = {name: i for i, name in enumerate(classes)}
    confusion = np.zeros((len(classes), len(classes)), dtype=int)
    skipped = 0
    for folder in sorted(p for p in args.data_dir.iterdir() if p.is_dir()):
        if folder.name not in index:
            print(f"Skipping '{folder.name}': not a class of the active model")
            continue
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() not in EXTENSIONS:
                continue
            image = cv2.imread(str(path))
            if image is None:
                skipped += 1
                continue
            result = identifier.identify(image, top_k=1)
            predicted = next(i for i, c in enumerate(classes) if c.replace("___", " – ").replace("_", " ") == result["predicted_crop"])
            confusion[index[folder.name], predicted] += 1

    total = int(confusion.sum())
    if total == 0:
        raise SystemExit("No test images found.")
    report = {
        "model_version": status["active_version"], "images": total, "unreadable": skipped,
        "accuracy": float(np.trace(confusion) / total), "classes": classes,
        "per_class": {
            c: {"support": int(confusion[i].sum()),
                "recall": float(confusion[i, i] / confusion[i].sum()) if confusion[i].sum() else None,
                "precision": float(confusion[i, i] / confusion[:, i].sum()) if confusion[:, i].sum() else None}
            for i, c in enumerate(classes)},
        "confusion_matrix": confusion.tolist(),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2))
    print(f"Accuracy {report['accuracy']:.4f} on {total} images (model {status['active_version']})")
    for name, row in report["per_class"].items():
        precision = "-" if row["precision"] is None else f"{row['precision']:.3f}"
        recall = "-" if row["recall"] is None else f"{row['recall']:.3f}"
        print(f"  {name:32s} n={row['support']:5d}  precision {precision}  recall {recall}")
    print(f"Written to {args.out}")


if __name__ == "__main__":
    main()
