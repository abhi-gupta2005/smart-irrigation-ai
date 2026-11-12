"""File-based model registry with versioning.

    ai_engine/models/water_prediction/
        registry.json                 {"active": "<version>", "versions": [...]}
        <version>/model.joblib        fitted sklearn Pipeline (preprocessing + estimator)
        <version>/quantile_low.joblib / quantile_high.joblib   prediction-interval models
        <version>/metadata.json       algorithm, metrics, feature lists, library versions ...

Every training run writes a new version directory; ``activate`` switches the version served
by the API (and allows rolling back).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

MODELS_DIR = Path(__file__).resolve().parents[1] / "models"
WATER_DIR_NAME = "water_prediction"
CROP_ID_DIR_NAME = "crop_identification"


class ModelRegistry:
    def __init__(self, family: str = WATER_DIR_NAME, models_dir: Optional[Path] = None) -> None:
        self.root = Path(models_dir or MODELS_DIR) / family
        self.index_path = self.root / "registry.json"

    def _read(self) -> dict:
        if not self.index_path.exists():
            return {"active": None, "versions": []}
        try:
            return json.loads(self.index_path.read_text())
        except (OSError, ValueError):
            return {"active": None, "versions": []}

    def _write(self, index: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(json.dumps(index, indent=2))

    def version_dir(self, version: str) -> Path:
        return self.root / version

    def register(self, version: str, summary: dict, activate: bool = True) -> None:
        index = self._read()
        index["versions"] = [v for v in index["versions"] if v.get("version") != version]
        index["versions"].append({"version": version, **summary})
        if activate or not index.get("active"):
            index["active"] = version
        self._write(index)

    def activate(self, version: str) -> None:
        index = self._read()
        if version not in [v["version"] for v in index["versions"]]:
            raise KeyError(f"Unknown model version '{version}'")
        index["active"] = version
        self._write(index)

    @property
    def active_version(self) -> Optional[str]:
        return self._read().get("active")

    def versions(self) -> List[dict]:
        return self._read().get("versions", [])

    def metadata(self, version: Optional[str] = None) -> Optional[dict]:
        version = version or self.active_version
        if not version:
            return None
        path = self.version_dir(version) / "metadata.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            return None
