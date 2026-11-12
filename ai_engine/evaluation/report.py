"""Write the model-comparison report (Markdown + figures) from a training run's metadata.

Every figure and number comes from the ``metadata`` produced by train_water_model.py.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

# Chart tokens (light surface): one series -> one colour; recessive solid hairline grid.
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#e6e5e0"
SERIES_1 = "#2a78d6"
NEUTRAL = "#a8a79f"

DISPLAY_NAMES = {
    "random_forest": "Random Forest", "xgboost": "XGBoost", "gradient_boosting": "Gradient Boosting",
    "et_baseline": "ET baseline (FAO-56)", "no_irrigation_reference": "Always 0 mm (reference)",
}


def _style(ax) -> None:
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9, length=0)
    ax.title.set_color(TEXT)
    ax.xaxis.label.set_color(TEXT_SECONDARY)
    ax.yaxis.label.set_color(TEXT_SECONDARY)


def _figure(width: float, height: float):
    fig, ax = plt.subplots(figsize=(width, height), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    _style(ax)
    return fig, ax


def plot_model_comparison(metadata: dict, path: Path) -> None:
    order = ["xgboost", "gradient_boosting", "random_forest", "et_baseline", "no_irrigation_reference"]
    names = [n for n in order if n in metadata["results"]]
    names.sort(key=lambda n: metadata["results"][n]["test"]["mae_mm"])
    values = [metadata["results"][n]["test"]["mae_mm"] for n in names]
    fig, ax = _figure(7.2, 2.9)
    bars = ax.barh([DISPLAY_NAMES[n] for n in names], values, height=0.55, color=SERIES_1)
    ax.invert_yaxis()
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_xlabel("Mean absolute error on the test split (mm / day) – lower is better")
    ax.set_title("Water-requirement models vs. ET baseline", fontsize=11, loc="left", pad=10)
    for bar, value in zip(bars, values):
        ax.text(value + max(values) * 0.012, bar.get_y() + bar.get_height() / 2, f"{value:.2f}",
                va="center", fontsize=9, color=TEXT)
    ax.set_xlim(0, max(values) * 1.12)
    fig.tight_layout()
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def plot_predicted_vs_actual(sample: pd.DataFrame, algorithm: str, path: Path) -> None:
    fig, ax = _figure(5.2, 4.6)
    limit = float(max(sample["actual_mm"].max(), sample["predicted_mm"].max())) * 1.04
    ax.plot([0, limit], [0, limit], color=NEUTRAL, linewidth=1)
    ax.scatter(sample["actual_mm"], sample["predicted_mm"], s=9, color=SERIES_1, alpha=0.35, linewidths=0)
    ax.text(limit * 0.97, limit * 0.9, "perfect prediction", ha="right", fontsize=8, color=TEXT_SECONDARY)
    ax.set_xlim(0, limit)
    ax.set_ylim(0, limit)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_xlabel("Actual requirement in the simulation (mm)")
    ax.set_ylabel("Predicted requirement (mm)")
    ax.set_title(f"{DISPLAY_NAMES.get(algorithm, algorithm)}: predicted vs. actual (test sample)",
                 fontsize=11, loc="left", pad=10)
    fig.tight_layout()
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def plot_importance(metadata: dict, path: Path, top: int = 12) -> None:
    items = metadata["permutation_importance"][:top]
    fig, ax = _figure(7.2, 4.2)
    ax.barh([i["feature"] for i in items], [i["mae_increase_mm"] for i in items], height=0.6, color=SERIES_1)
    ax.invert_yaxis()
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_xlabel("Increase in test MAE when the feature is shuffled (mm)")
    ax.set_title("Which inputs the selected model relies on (permutation importance)", fontsize=11,
                 loc="left", pad=10)
    fig.tight_layout()
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def _row(name: str, r: dict) -> str:
    t = r["test"]
    return (f"| {DISPLAY_NAMES.get(name, name)} | {t['mae_mm']:.2f} | {t['rmse_mm']:.2f} | {t['r2']:.3f} | "
            f"{t['mae_on_irrigation_days_mm']:.2f} | {t['precision']:.3f} | {t['recall']:.3f} | "
            f"{t['f1']:.3f} | {t['season_volume_ratio']:.2f} |")


def write_report(metadata: dict, predictions_sample: pd.DataFrame, report_dir: Path) -> Path:
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    plot_model_comparison(metadata, report_dir / "model_comparison.png")
    plot_predicted_vs_actual(predictions_sample, metadata["algorithm"], report_dir / "predicted_vs_actual.png")
    plot_importance(metadata, report_dir / "feature_importance.png")
    (report_dir / "metrics.json").write_text(json.dumps(
        {k: metadata[k] for k in ("version", "created_at", "algorithm", "results", "interval",
                                  "permutation_importance", "dataset", "libraries", "fast_mode")}, indent=2))

    ds, res, iv = metadata["dataset"], metadata["results"], metadata["interval"]
    best = metadata["algorithm"]
    order = sorted(res, key=lambda n: res[n]["test"]["mae_mm"])
    base, sel = res["et_baseline"]["test"], res[best]["test"]
    change = (base["mae_mm"] - sel["mae_mm"]) / base["mae_mm"] * 100.0 if base["mae_mm"] else 0.0
    lines = [
        "# Water-requirement model evaluation",
        "",
        f"*Generated automatically by `ai_engine/training/train_water_model.py` – model version "
        f"`{metadata['version']}`, {metadata['created_at'][:19]} UTC.*",
        "",
    ]
    if metadata.get("fast_mode"):
        lines += ["> **FAST MODE RUN** – reduced model sizes for a smoke test. Do not quote these numbers.", ""]
    lines += [
        "## What these numbers mean (read first)",
        "",
        "The models were trained and tested on a **simulated** dataset: a daily FAO-56 root-zone",
        "water-balance simulation with noisy sensor readings, imperfect weather forecasts and missing",
        "values (see `ai_engine/data_processing/dataset_generator.py`). The metrics below therefore measure",
        "how well each method recovers the simulated agronomic requirement from realistic, imperfect",
        "inputs. They are **not** field-validated accuracy figures. Before relying on absolute numbers on",
        "a real farm, log real irrigation data and retrain (`python -m ai_engine.training.retrain`).",
        "",
        "## Dataset",
        "",
        f"- Source: {ds['source']} – {ds['kind']}",
        f"- Rows: {ds['rows_simulated']:,} simulated days from {ds['field_seasons']} field-seasons"
        + (f" + {ds['rows_logged_field_data']:,} logged field rows" if ds.get("rows_logged_field_data") else ""),
        f"- Split by field-season (no leakage between splits): train {ds['train_rows']:,} / "
        f"validation {ds['validation_rows']:,} / test {ds['test_rows']:,} rows",
        f"- Days that need irrigation: {ds['share_irrigation_days'] * 100:.1f} % "
        f"(mean requirement on those days {ds['mean_need_on_irrigation_days_mm']:.1f} mm)",
        "",
        "## Model comparison (test split – never used for training, tuning or model selection)",
        "",
        "| Model | MAE (mm) | RMSE (mm) | R² | MAE on irrigation days (mm) | Precision | Recall | F1 | Volume ratio |",
        "|---|---|---|---|---|---|---|---|---|",
        *[_row(n, res[n]) for n in order],
        "",
        "*Precision / recall / F1 score the yes-or-no decision “irrigation required today”. Volume ratio is",
        "total predicted water ÷ total required water (1.00 = neither over- nor under-irrigating overall).*",
        "",
        "![Model comparison](model_comparison.png)",
        "",
        "## Selected model",
        "",
        "Each ML candidate is a two-stage *hurdle* model: a classifier answers “is irrigation required",
        "today?” and a regressor trained on irrigation days answers “how much?”.",
        "",
        f"**{DISPLAY_NAMES.get(best, best)}** was selected because it had the lowest MAE on the validation "
        f"split (parameters: `{json.dumps(res[best]['params'])}`).",
        "",
        f"- Test MAE {sel['mae_mm']:.2f} mm vs. {base['mae_mm']:.2f} mm for the ET baseline "
        f"({abs(change):.0f} % {'lower' if change >= 0 else 'higher'}).",
        f"- Irrigation decision: precision {sel['precision']:.3f}, recall {sel['recall']:.3f}, "
        f"F1 {sel['f1']:.3f} (baseline F1 {base['f1']:.3f}).",
        f"- Decision threshold on P(irrigation required), tuned on validation data: "
        f"{res[best]['probability_threshold']:.2f}.",
        "",
        "![Predicted vs actual](predicted_vs_actual.png)",
        "",
        "## Uncertainty",
        "",
        "Two quantile models (10 % and 90 %) give an 80 % prediction interval for the amount, and the",
        "classifier's probability is reported as the confidence of the yes/no decision.",
        "",
        f"- Measured interval coverage on test irrigation days: "
        f"{iv['test_coverage_on_irrigation_days'] * 100:.1f} % (nominal 80 %).",
        f"- Mean interval width on irrigation days: {iv['mean_width_on_irrigation_days_mm']:.1f} mm.",
        "",
        "## What drives the predictions",
        "",
        "![Feature importance](feature_importance.png)",
        "",
        "| Feature | Increase in MAE when shuffled (mm) |",
        "|---|---|",
        *[f"| `{i['feature']}` | {i['mae_increase_mm']:.3f} |" for i in metadata["permutation_importance"][:12]],
        "",
        "## Reproducibility",
        "",
        "```",
        "python -m ai_engine.data_processing.dataset_generator --seasons 600 --seed 42",
        "python -m ai_engine.training.train_water_model",
        "```",
        "",
        "Library versions used for this run: "
        + ", ".join(f"{k} {v}" for k, v in metadata["libraries"].items()) + ".",
        f"Total training time: {metadata['training_seconds']:.0f} s.",
        "",
    ]
    path = report_dir / "water_model_report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
