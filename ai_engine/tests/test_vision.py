"""Crop-health screening (OpenCV) and the crop-identification pipeline (PyTorch)."""
import cv2
import numpy as np
import pytest

from ai_engine.crop_health.analyzer import (
    analyze_health, assess_image_quality, decode_image, visual_characteristics,
)
from ai_engine.crop_identification.classifier import CropIdentifier, crop_category, crop_name_from_label


def leaf_image(spots=0, yellow=False, holes=0, size=720, texture=True):
    rng = np.random.default_rng(11)
    img = np.zeros((size, size, 3), np.uint8)
    img[:] = (40, 70, 110)  # soil (BGR)
    for cx, cy, angle in [(250, 270, 20), (470, 300, -30), (360, 500, 80)]:
        cv2.ellipse(img, (cx, cy), (170, 80), angle, 0, 360, (45, 150, 50), -1)
    if yellow:
        cv2.ellipse(img, (470, 300), (110, 55), -30, 0, 360, (40, 210, 225), -1)
    for _ in range(spots):
        cv2.circle(img, (int(rng.integers(180, 540)), int(rng.integers(220, 360))), int(rng.integers(5, 9)),
                   (30, 70, 120), -1)
    for _ in range(holes):
        cv2.circle(img, (int(rng.integers(300, 420)), int(rng.integers(470, 530))), 8, (15, 15, 15), -1)
    if texture:
        img = np.clip(img.astype(np.int16) + rng.integers(-18, 18, img.shape), 0, 255).astype(np.uint8)
    return img


def test_image_quality_checks():
    good = assess_image_quality(leaf_image())
    assert good["rating"] in ("good", "acceptable") and good["usable"]
    assert not any("blurry" in i or "dark" in i or "Resolution" in i for i in good["issues"])
    blurry = assess_image_quality(cv2.GaussianBlur(leaf_image(), (51, 51), 0))
    assert blurry["rating"] == "poor" and any("blurry" in i for i in blurry["issues"])
    dark = assess_image_quality((leaf_image() * 0.15).astype(np.uint8))
    assert not dark["usable"] and any("dark" in i for i in dark["issues"])
    tiny = assess_image_quality(cv2.resize(leaf_image(), (120, 120)))
    assert tiny["rating"] == "poor" and any("Resolution" in i for i in tiny["issues"])


def test_healthy_leaf_has_no_findings_and_soil_is_not_counted_as_dry_tissue():
    report = analyze_health(leaf_image())
    assert report["overall"] == "no_visible_issues" and report["observations"] == []
    assert report["metrics"]["green_pct"] > 95 and report["metrics"]["brown_pct"] < 1.0
    assert 15 < report["plant_coverage_pct"] < 40


def test_symptoms_are_detected_and_worded_as_observations():
    spots = analyze_health(leaf_image(spots=30))
    kinds = {o["type"]: o for o in spots["observations"]}
    assert "brown_spots" in kinds and kinds["brown_spots"]["count"] >= 15
    assert spots["overall"] in ("needs_attention", "possible_concern")

    yellow = analyze_health(leaf_image(yellow=True))
    y = next(o for o in yellow["observations"] if o["type"] == "yellowing")
    assert y["severity"] in ("moderate", "marked") and 8 < y["affected_area_pct"] < 30

    holes = analyze_health(leaf_image(holes=6))
    assert next(o for o in holes["observations"] if o["type"] == "holes")["count"] >= 4

    for report in (spots, yellow, holes):
        assert "not a diagnosis" in report["disclaimer"] and report["next_steps"]
        assert all(o["confidence"] in ("low", "medium") for o in report["observations"])  # never "high"
        assert all(c["confidence"] == "low" for c in report["possible_concerns"])
        assert all(word not in str(report).lower() for word in ("diagnosed", "is infected", "has disease"))


def test_poor_images_lower_confidence_and_non_plant_images_are_unknown():
    blurry = analyze_health(cv2.GaussianBlur(leaf_image(spots=30), (41, 41), 0))
    assert blurry["overall_confidence"] == "low" and blurry["next_steps"][0].startswith("Retake")
    soil = analyze_health(np.full((500, 500, 3), (40, 70, 110), np.uint8))
    assert soil["overall"] == "unknown" and soil["observations"] == []
    with pytest.raises(ValueError):
        analyze_health(np.zeros((10, 10), np.uint8))
    with pytest.raises(ValueError):
        decode_image(b"not an image")


def test_visual_characteristics():
    stats = visual_characteristics(leaf_image())
    assert 100 < stats["mean_hue_deg"] < 140 and stats["plant_coverage_pct"] > 15
    assert visual_characteristics(np.full((300, 300, 3), (40, 70, 110), np.uint8)) == {"plant_coverage_pct": 0.0}


def test_crop_identifier_reports_untrained_state_honestly(tmp_path):
    identifier = CropIdentifier(tmp_path)
    assert identifier.available is False
    result = identifier.identify(leaf_image())
    assert result["status"] == "model_not_trained" and result["predicted_crop"] is None
    assert result["alternatives"] == [] and "train_crop_classifier" in result["message"]
    assert crop_category("Tomato___Late_blight") == "vegetable" and crop_category("corn_leaf") == "cereal"
    assert crop_category("unicorn") == "unknown" and crop_name_from_label("Tomato___Late_blight") == "Tomato – Late blight"


def test_crop_classifier_training_pipeline_smoke(tmp_path):
    """Pipeline test on SYNTHETIC coloured patterns (not crops): proves that training, saving,
    registering, loading and inference work end to end. It says nothing about real accuracy."""
    pytest.importorskip("torch")
    pytest.importorskip("torchvision")
    from ai_engine.training import train_crop_classifier

    rng = np.random.default_rng(0)
    colours = {"class_red": (40, 40, 200), "class_green": (40, 180, 40), "class_blue": (200, 60, 40)}
    for name, colour in colours.items():
        folder = tmp_path / "data" / name
        folder.mkdir(parents=True)
        for i in range(24):
            img = np.clip(np.full((72, 72, 3), colour, np.int16) + rng.integers(-35, 35, (72, 72, 3)), 0, 255)
            cv2.imwrite(str(folder / f"{i}.png"), img.astype(np.uint8))

    args = train_crop_classifier.parse_args([
        "--data-dir", str(tmp_path / "data"), "--models-dir", str(tmp_path / "models"), "--arch", "small_cnn",
        "--epochs", "4", "--image-size", "64", "--batch-size", "16", "--cpu", "--synthetic-smoke-test"])
    metadata = train_crop_classifier.train(args)
    assert metadata["classes"] == ["class_blue", "class_green", "class_red"]
    assert metadata["best_val_accuracy"] >= 0.9 and len(metadata["history"]) == 4

    identifier = CropIdentifier(tmp_path / "models")
    assert identifier.available and identifier.status()["smoke_test_only"] is True
    green = np.full((200, 200, 3), colours["class_green"], np.uint8)
    result = identifier.identify(green)
    assert result["status"] == "completed" and result["predicted_crop"] == "class green"
    assert result["confidence"] > 0.6 and len(result["alternatives"]) == 2
    assert "synthetic" in result["message"]  # the result itself says it is not a real crop model
