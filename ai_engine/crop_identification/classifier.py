"""Crop-identification inference.

INTEGRATION STATUS – READ THIS
------------------------------
The repository ships the complete training / evaluation / inference pipeline but NO
trained weights: no labelled crop-image dataset was available in the environment the
project was built in. Until a model is trained, ``CropIdentifier.available`` is False and
``identify`` returns ``status = "model_not_trained"`` with instructions – it never
guesses a crop name.

To activate:
    1. Put images in  ai_engine/data/crop_images/<crop_name>/*.jpg   (one folder per class,
       e.g. the PlantVillage dataset or your own field photos).
    2. python -m ai_engine.training.train_crop_classifier --arch mobilenet_v3_small --pretrained
    3. Restart the backend. The new version is picked up from the model registry.
"""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from ai_engine.data_processing.agronomy import CROPS
from ai_engine.inference.registry import CROP_ID_DIR_NAME, ModelRegistry

log = logging.getLogger(__name__)

NOT_TRAINED_MESSAGE = (
    "The crop-identification model has not been trained yet. Add labelled images under "
    "ai_engine/data/crop_images/<crop>/ and run "
    "`python -m ai_engine.training.train_crop_classifier`. Crop health screening works without it."
)


def crop_category(label: str) -> str:
    """Category for a class label such as 'tomato' or 'Tomato___Late_blight'."""
    key = label.lower().replace("-", "_").split("___")[0].split("_")[0].strip()
    aliases = {"corn": "maize", "pepper": "chilli", "peanut": "groundnut", "paddy": "rice"}
    key = aliases.get(key, key)
    return CROPS[key].category if key in CROPS else "unknown"


def crop_name_from_label(label: str) -> str:
    return label.replace("___", " – ").replace("_", " ").strip()


class CropIdentifier:
    def __init__(self, models_dir: Optional[Path] = None) -> None:
        self.registry = ModelRegistry(CROP_ID_DIR_NAME, models_dir)
        self._lock = threading.Lock()
        self._loaded_version: Optional[str] = None
        self._model = None
        self._meta: Dict = {}
        self.load_error: Optional[str] = None

    def _ensure_loaded(self) -> None:
        version = self.registry.active_version
        with self._lock:
            if version == self._loaded_version and (self._model is not None or self.load_error):
                return
            self._model, self._meta, self.load_error = None, {}, None
            self._loaded_version = version
            if not version:
                self.load_error = NOT_TRAINED_MESSAGE
                return
            directory = self.registry.version_dir(version)
            try:
                import torch

                from ai_engine.crop_identification.model import build_model

                meta = json.loads((directory / "metadata.json").read_text())
                model = build_model(meta["arch"], len(meta["classes"]), pretrained=False)
                state = torch.load(directory / "model.pt", map_location="cpu", weights_only=True)
                model.load_state_dict(state)
                model.eval()
                self._model, self._meta = model, meta
            except ImportError:
                self.load_error = ("PyTorch is not installed in this environment "
                                   "(pip install -r ai_engine/requirements-vision.txt).")
            except Exception as exc:
                self.load_error = f"Crop model {version} could not be loaded: {exc.__class__.__name__}: {exc}"
                log.error(self.load_error)

    @property
    def available(self) -> bool:
        self._ensure_loaded()
        return self._model is not None

    def status(self) -> dict:
        self._ensure_loaded()
        return {
            "available": self._model is not None,
            "active_version": self._loaded_version,
            "arch": self._meta.get("arch"),
            "classes": self._meta.get("classes", []),
            "validation_accuracy": self._meta.get("best_val_accuracy"),
            "trained_on": self._meta.get("dataset"),
            "smoke_test_only": bool(self._meta.get("synthetic_smoke_test", False)),
            "message": self.load_error,
        }

    def identify(self, bgr: np.ndarray, top_k: int = 3) -> dict:
        """Classify a BGR image. Returns a dict with ``status`` 'completed' or 'model_not_trained'."""
        self._ensure_loaded()
        if self._model is None:
            return {"status": "model_not_trained", "message": self.load_error or NOT_TRAINED_MESSAGE,
                    "predicted_crop": None, "crop_category": None, "confidence": None, "alternatives": []}
        import cv2
        import torch

        size = int(self._meta.get("input_size", 160))
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        scale = (size * 1.15) / min(h, w)
        rgb = cv2.resize(rgb, (max(size, int(round(w * scale))), max(size, int(round(h * scale)))),
                         interpolation=cv2.INTER_AREA)
        h, w = rgb.shape[:2]
        top, left = (h - size) // 2, (w - size) // 2
        crop = rgb[top:top + size, left:left + size].astype(np.float32) / 255.0
        mean = np.array(self._meta.get("mean", (0.485, 0.456, 0.406)), dtype=np.float32)
        std = np.array(self._meta.get("std", (0.229, 0.224, 0.225)), dtype=np.float32)
        tensor = torch.from_numpy(((crop - mean) / std).transpose(2, 0, 1)).unsqueeze(0)
        with torch.no_grad():
            probs = torch.softmax(self._model(tensor), dim=1)[0].numpy()
        classes: List[str] = self._meta["classes"]
        order = np.argsort(-probs)[:max(1, top_k)]
        ranked = [{"label": classes[i], "crop": crop_name_from_label(classes[i]),
                   "category": crop_category(classes[i]), "confidence": round(float(probs[i]), 4)}
                  for i in order]
        best = ranked[0]
        note = None
        if best["confidence"] < 0.5:
            note = "Low confidence – the image may show a crop the model was not trained on."
        if self._meta.get("synthetic_smoke_test"):
            note = "This model was trained on synthetic test images only and is not usable for real crops."
        return {
            "status": "completed", "message": note, "predicted_crop": best["crop"],
            "crop_category": best["category"], "confidence": best["confidence"],
            "alternatives": ranked[1:], "model_version": self._loaded_version,
            "known_classes": len(classes),
        }


_default: Optional[CropIdentifier] = None


def get_identifier(models_dir: Optional[Path] = None) -> CropIdentifier:
    global _default
    if _default is None or (models_dir is not None and Path(models_dir) / CROP_ID_DIR_NAME != _default.registry.root):
        _default = CropIdentifier(models_dir)
    return _default
