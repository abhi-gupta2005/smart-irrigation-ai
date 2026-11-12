# Water-requirement model evaluation

*Generated automatically by `ai_engine/training/train_water_model.py` – model version `v20261111-151354`, 2026-11-11T15:13:55 UTC.*

## What these numbers mean (read first)

The models were trained and tested on a **simulated** dataset: a daily FAO-56 root-zone
water-balance simulation with noisy sensor readings, imperfect weather forecasts and missing
values (see `ai_engine/data_processing/dataset_generator.py`). The metrics below therefore measure
how well each method recovers the simulated agronomic requirement from realistic, imperfect
inputs. They are **not** field-validated accuracy figures. Before relying on absolute numbers on
a real farm, log real irrigation data and retrain (`python -m ai_engine.training.retrain`).

## Dataset

- Source: water_training.csv (existing file) – FAO-56 water-balance simulation (not field-measured)
- Rows: 84,685 simulated days from 600 field-seasons
- Split by field-season (no leakage between splits): train 59,310 / validation 12,705 / test 12,670 rows
- Days that need irrigation: 18.7 % (mean requirement on those days 52.2 mm)

## Model comparison (test split – never used for training, tuning or model selection)

| Model | MAE (mm) | RMSE (mm) | R² | MAE on irrigation days (mm) | Precision | Recall | F1 | Volume ratio |
|---|---|---|---|---|---|---|---|---|
| Gradient Boosting | 3.60 | 15.53 | 0.619 | 13.91 | 0.872 | 0.766 | 0.816 | 0.89 |
| Random Forest | 3.65 | 15.71 | 0.610 | 15.29 | 0.894 | 0.731 | 0.804 | 0.84 |
| XGBoost | 3.69 | 15.98 | 0.596 | 14.64 | 0.868 | 0.763 | 0.812 | 0.87 |
| ET baseline (FAO-56) | 3.97 | 16.19 | 0.586 | 11.62 | 0.795 | 0.822 | 0.808 | 1.05 |
| Always 0 mm (reference) | 9.31 | 26.82 | -0.137 | 49.83 | 0.000 | 0.000 | 0.000 | 0.00 |

*Precision / recall / F1 score the yes-or-no decision “irrigation required today”. Volume ratio is
total predicted water ÷ total required water (1.00 = neither over- nor under-irrigating overall).*

![Model comparison](model_comparison.png)

## Selected model

Each ML candidate is a two-stage *hurdle* model: a classifier answers “is irrigation required
today?” and a regressor trained on irrigation days answers “how much?”.

**XGBoost** was selected because it had the lowest MAE on the validation split (parameters: `{"n_estimators": 800, "max_depth": 5, "learning_rate": 0.05}`).

- Test MAE 3.69 mm vs. 3.97 mm for the ET baseline (7 % lower).
- Irrigation decision: precision 0.868, recall 0.763, F1 0.812 (baseline F1 0.808).
- Decision threshold on P(irrigation required), tuned on validation data: 0.55.

![Predicted vs actual](predicted_vs_actual.png)

## Uncertainty

Two quantile models (10 % and 90 %) give an 80 % prediction interval for the amount, and the
classifier's probability is reported as the confidence of the yes/no decision.

- Measured interval coverage on test irrigation days: 70.7 % (nominal 80 %).
- Mean interval width on irrigation days: 10.1 mm.

## What drives the predictions

![Feature importance](feature_importance.png)

| Feature | Increase in MAE when shuffled (mm) |
|---|---|
| `depletion_excess_mm` | 5.311 |
| `raw_mm` | 1.842 |
| `depletion_mm` | 1.025 |
| `baseline_need_mm` | 0.915 |
| `last_irrigation_mm` | 0.524 |
| `taw_mm` | 0.505 |
| `days_since_irrigation` | 0.473 |
| `root_depth_m` | 0.277 |
| `water_applied_7d_mm` | 0.145 |
| `rain_last_72h_mm` | 0.144 |
| `effective_forecast_rain_mm` | 0.105 |
| `rain_last_24h_mm` | 0.081 |

## Reproducibility

```
python -m ai_engine.data_processing.dataset_generator --seasons 600 --seed 42
python -m ai_engine.training.train_water_model
```

Library versions used for this run: python 3.13.18, scikit-learn 1.9.1, xgboost 3.4.1, numpy 2.5.3, pandas 3.0.5.
Total training time: 286 s.
