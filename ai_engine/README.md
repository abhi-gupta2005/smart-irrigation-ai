# AI engine

```
data_processing/     agronomy tables, FAO-56 equations, feature engineering, dataset generator
water_prediction/    hurdle model, ET baseline, irrigation-window recommendation
training/            train_water_model, retrain, train_crop_classifier
evaluation/          metrics, report writer, stand-alone evaluation scripts, reports/
inference/           model registry, water predictor (with baseline fallback)
crop_health/         OpenCV screening
crop_identification/ PyTorch model definitions and classifier wrapper
models/              registered model versions (water_prediction/ is shipped)
data/                water_training.csv (simulated), crop_images/ (empty: add your photos)
tests/               26 tests
```

**Read `docs/ML_AND_AI.md` before using any number from this folder.** In short: the water
model is trained on simulated FAO-56 data and is not field-validated; crop-health screening
is rule-based; crop identification ships without a trained model.

## Commands (run from the repository root)

```bash
python -m pip install -r ai_engine/requirements.txt

python -m ai_engine.data_processing.dataset_generator --seasons 600 --seed 42   # regenerate the data
python -m ai_engine.training.train_water_model            # train, compare, register, write the report
python -m ai_engine.training.train_water_model --fast     # quick run for a smoke test
python -m ai_engine.evaluation.evaluate_water_models      # evaluate the active model on fresh simulated data
python -m ai_engine.training.retrain --field-data ai_engine/data/field_log.csv   # add logged field data

python -m pip install -r ai_engine/requirements-vision.txt                       # PyTorch, only for crop identification
python -m ai_engine.training.train_crop_classifier --arch mobilenet_v3_small --pretrained --epochs 15

python -m pytest ai_engine/tests -q
```

The shipped model files were saved with scikit-learn 1.9.1 and xgboost 3.4.1 (pinned). With
other versions the predictor falls back to the ET baseline until you retrain.

Latest evaluation: `evaluation/reports/water_model_report.md`.
