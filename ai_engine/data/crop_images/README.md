# Crop image dataset (not included)

Put labelled crop photographs here to train the crop-identification model – one folder per class:

```
ai_engine/data/crop_images/
    wheat/      img001.jpg, img002.jpg, ...
    tomato/     ...
    maize/      ...
```

Suitable public datasets: PlantVillage (leaf images, 14 crops), or your own field photos
(at least ~100 images per class is a sensible minimum). Then run:

```
pip install -r ai_engine/requirements-vision.txt
python -m ai_engine.training.train_crop_classifier --arch mobilenet_v3_small --pretrained --epochs 15
```

No dataset and no trained weights are shipped with the project, so crop identification reports
"model not trained" until this step has been done.
