"""Camera / upload crop analysis: storage, asynchronous processing, reports, access control."""
import cv2
import numpy as np
from sqlalchemy import select

from app.models import CropImage, Notification
from app.services.crop_analysis_service import sniff_image_type

from .conftest import make_crop_record, make_farm, make_field

API = "/api/v1/ai"


def leaf_photo(spots: int = 0, yellow: bool = False, size: int = 720) -> bytes:
    """Synthetic test image: textured green leaves on soil, optionally with brown spots / yellowing."""
    rng = np.random.default_rng(7)
    img = np.zeros((size, size, 3), np.uint8)
    img[:] = (40, 70, 110)
    for cx, cy, angle in [(250, 270, 20), (470, 300, -30), (360, 500, 80)]:
        cv2.ellipse(img, (cx, cy), (170, 80), angle, 0, 360, (45, 150, 50), -1)
    if yellow:
        cv2.ellipse(img, (470, 300), (110, 55), -30, 0, 360, (40, 210, 225), -1)
    for _ in range(spots):
        x, y = int(rng.integers(180, 540)), int(rng.integers(220, 360))
        cv2.circle(img, (x, y), int(rng.integers(5, 9)), (30, 70, 120), -1)
    img = np.clip(img.astype(np.int16) + rng.integers(-18, 18, img.shape), 0, 255).astype(np.uint8)  # texture
    ok, encoded = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    assert ok
    return encoded.tobytes()


def setup_field(client, auth):
    farm = make_farm(client, auth)
    field = make_field(client, auth, farm["id"])
    make_crop_record(client, auth, field["id"], "tomato")
    return farm, field


def upload(client, auth, farm, field, data: bytes, name="leaf.jpg", via="camera"):
    return client.post(f"{API}/analyses", headers=auth, files={"file": (name, data, "image/jpeg")},
                       data={"farm_id": farm["id"], "field_id": field["id"], "captured_via": via})


def test_analysis_of_a_leaf_with_brown_spots(client, auth, db):
    farm, field = setup_field(client, auth)
    response = upload(client, auth, farm, field, leaf_photo(spots=30))
    assert response.status_code == 202
    queued = response.json()
    assert queued["status"] == "pending" and queued["captured_via"] == "camera"

    result = client.get(f"{API}/analyses/{queued['id']}", headers=auth).json()  # background task has run
    assert result["status"] == "completed" and result["completed_at"]
    assert result["image_quality"]["rating"] in ("good", "acceptable") and result["image_quality"]["usable"]
    report = result["health_report"]
    kinds = {o["type"] for o in report["observations"]}
    assert "brown_spots" in kinds and report["metrics"]["brown_spot_count"] >= 15
    assert result["overall_health"] in ("needs_attention", "possible_concern")
    assert report["next_steps"] and "not a diagnosis" in report["disclaimer"]
    # observations are never worded as a confirmed disease
    text = str(report).lower()
    assert "diagnosed" not in text and "is infected" not in text
    assert all(c["confidence"] == "low" for c in report["possible_concerns"])

    crop = result["crop_identification"]
    assert crop["status"] == "model_not_trained" and crop["predicted_crop"] is None  # no fabricated crop name
    assert "train_crop_classifier" in crop["message"]
    assert crop["registered_crop"]["name"] == "tomato" and "not an AI result" in crop["registered_crop"]["note"]
    assert crop["visual_characteristics"]["plant_coverage_pct"] > 10

    db.expire_all()
    assert db.scalar(select(Notification).where(Notification.type == "crop_health_warning")) is not None


def test_healthy_leaf_and_yellowing(client, auth):
    farm, field = setup_field(client, auth)
    healthy = upload(client, auth, farm, field, leaf_photo(), via="upload").json()
    healthy = client.get(f"{API}/analyses/{healthy['id']}", headers=auth).json()
    assert healthy["overall_health"] == "no_visible_issues" and healthy["health_report"]["observations"] == []

    yellow = upload(client, auth, farm, field, leaf_photo(yellow=True)).json()
    yellow = client.get(f"{API}/analyses/{yellow['id']}", headers=auth).json()
    assert "yellowing" in {o["type"] for o in yellow["health_report"]["observations"]}

    history = client.get(f"{API}/analyses?field_id={field['id']}", headers=auth).json()
    assert len(history) == 2 and history[0]["id"] == yellow["id"]  # newest first


def test_image_without_plants_is_reported_as_unknown(client, auth):
    farm, field = setup_field(client, auth)
    soil = np.full((400, 400, 3), (40, 70, 110), np.uint8)
    _, encoded = cv2.imencode(".png", soil)
    queued = client.post(f"{API}/analyses", headers=auth, files={"file": ("soil.png", encoded.tobytes(), "image/png")},
                         data={"farm_id": farm["id"], "field_id": field["id"]}).json()
    result = client.get(f"{API}/analyses/{queued['id']}", headers=auth).json()
    assert result["status"] == "completed" and result["overall_health"] == "unknown"
    assert "Too little plant material" in result["health_report"]["summary"]


def test_invalid_uploads_are_rejected(client, auth):
    farm, field = setup_field(client, auth)
    assert upload(client, auth, farm, field, b"").json()["code"] == "empty_file"
    assert upload(client, auth, farm, field, b"this is not an image", "x.jpg").json()["code"] == "unsupported_type"
    fake = b"\xff\xd8\xff" + b"0" * 200  # JPEG magic bytes but not decodable
    assert upload(client, auth, farm, field, fake).json()["code"] == "invalid_image"
    too_big = b"\xff\xd8\xff" + b"0" * (9 * 1024 * 1024)
    assert upload(client, auth, farm, field, too_big).json()["code"] == "file_too_large"

    other_farm = make_farm(client, auth, name="Other farm")
    mismatch = upload(client, auth, other_farm, field, leaf_photo())
    assert mismatch.status_code == 400 and mismatch.json()["code"] == "field_farm_mismatch"
    assert sniff_image_type(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == ("image/webp", "webp")


def test_images_are_private_to_their_owner(client, auth, other_auth, db):
    farm, field = setup_field(client, auth)
    data = leaf_photo()
    queued = upload(client, auth, farm, field, data).json()

    image = client.get(f"{API}/images/{queued['image_id']}", headers=auth)
    assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg" and image.content == data
    assert client.get(f"{API}/images/{queued['image_id']}").status_code == 401
    assert client.get(f"{API}/images/{queued['image_id']}", headers=other_auth).status_code == 404
    assert client.get(f"{API}/analyses/{queued['id']}", headers=other_auth).status_code == 404
    assert client.get(f"{API}/analyses", headers=other_auth).json() == []
    assert upload(client, other_auth, farm, field, data).status_code == 404  # cannot attach to foreign farm

    stored = db.scalar(select(CropImage))
    assert stored.storage_path.split("/")[1:3] == [farm["id"], field["id"]] and stored.width == 720

    assert client.delete(f"{API}/analyses/{queued['id']}", headers=other_auth).status_code == 404
    assert client.delete(f"{API}/analyses/{queued['id']}", headers=auth).status_code == 204
    assert client.get(f"{API}/images/{queued['image_id']}", headers=auth).status_code == 404


def test_model_status_endpoint(client, auth):
    status = client.get(f"{API}/models", headers=auth).json()
    assert status["crop_health"]["available"] is True
    assert status["crop_identification"]["available"] is False
    assert "not been trained" in status["crop_identification"]["message"]
