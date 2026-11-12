"""Evaluation metrics for the water-requirement models."""
from __future__ import annotations

from typing import Dict

import numpy as np
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

PROBABILITY_GRID = tuple(round(x, 2) for x in np.arange(0.25, 0.80, 0.05))


def regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, float]:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    mask = y_true > 0
    total = float(y_true.sum())
    return {
        "mae_mm": float(mean_absolute_error(y_true, y_pred)),
        "rmse_mm": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "r2": float(r2_score(y_true, y_pred)),
        "mae_on_irrigation_days_mm": float(mean_absolute_error(y_true[mask], y_pred[mask])) if mask.any() else 0.0,
        "mean_bias_mm": float(np.mean(y_pred - y_true)),
        "season_volume_ratio": float(y_pred.sum() / total) if total > 0 else 0.0,
    }


def decision_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, float]:
    """Quality of the yes/no 'irrigation required' decision (positive = irrigation needed)."""
    truth = np.asarray(y_true) > 0
    pred = np.asarray(y_pred) > 0
    tp = int(np.sum(truth & pred))
    fp = int(np.sum(~truth & pred))
    fn = int(np.sum(truth & ~pred))
    tn = int(np.sum(~truth & ~pred))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "precision": precision, "recall": recall, "f1": f1,
        "accuracy": (tp + tn) / max(1, tp + fp + fn + tn),
        "true_positives": tp, "false_positives": fp, "false_negatives": fn, "true_negatives": tn,
    }


def evaluate(y_true: np.ndarray, output_mm: np.ndarray) -> Dict[str, float]:
    """Metrics for the final system output (depth in mm, 0 = no irrigation)."""
    output_mm = np.clip(np.asarray(output_mm, dtype=float), 0.0, None)
    return {**regression_metrics(y_true, output_mm), **decision_metrics(y_true, output_mm)}


def best_probability_threshold(y_true: np.ndarray, proba: np.ndarray, amount: np.ndarray) -> float:
    """Decision threshold on P(irrigation required) that minimises the MAE of the final output.

    Tuned on VALIDATION data only. Ties are broken towards the higher F1.
    """
    best = None
    for threshold in PROBABILITY_GRID:
        output = np.where(proba >= threshold, amount, 0.0)
        score = (regression_metrics(y_true, output)["mae_mm"], -decision_metrics(y_true, output)["f1"])
        if best is None or score < best[0]:
            best = (score, threshold)
    return float(best[1])
