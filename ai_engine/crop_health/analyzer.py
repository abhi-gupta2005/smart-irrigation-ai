"""Visual crop-health screening with classical computer vision (OpenCV).

What it does: measures image quality, separates plant material from background in HSV
colour space, and quantifies visible symptoms – yellowing, brown / necrotic areas,
discrete brown spots, pale (white-grey) patches and holes inside the leaf area.

What it does NOT do: diagnose a disease, pest or deficiency. Colour thresholds depend on
lighting and camera white balance, so every finding is reported as an *observation* with
a confidence level and a list of things a person should check next. The wording of the
report never states a diagnosis.
"""
from __future__ import annotations

from typing import Dict, List

import cv2
import numpy as np

ANALYZER_VERSION = "opencv-hsv-1.0"
DISCLAIMER = ("Automated visual screening only. These observations are not a diagnosis: similar "
              "symptoms can have different causes. Confirm in the field or with an agronomist "
              "before treating the crop.")

MAX_SIDE = 1024

# OpenCV HSV ranges (H: 0-179, S/V: 0-255)
GREEN = ((30, 40, 40), (90, 255, 255))
YELLOW = ((18, 70, 90), (29, 255, 255))
BROWN = ((5, 60, 40), (17, 255, 190))
PALE = ((0, 0, 175), (179, 38, 255))


def _resize(bgr: np.ndarray) -> np.ndarray:
    h, w = bgr.shape[:2]
    scale = MAX_SIDE / float(max(h, w))
    if scale < 1.0:
        bgr = cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return bgr


def assess_image_quality(bgr: np.ndarray) -> Dict:
    """Resolution, sharpness and exposure checks."""
    h, w = bgr.shape[:2]
    small = _resize(bgr)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean())
    contrast = float(gray.std())
    over = float((gray > 245).mean() * 100.0)
    under = float((gray < 12).mean() * 100.0)

    issues: List[str] = []
    severe = False
    if min(h, w) < 224:
        issues.append("Resolution is very low; details such as small spots cannot be seen.")
        severe = True
    elif min(h, w) < 480:
        issues.append("Resolution is low; small symptoms may be missed.")
    if sharpness < 40:
        issues.append("The image is blurry. Hold the camera steady and focus on the leaves.")
        severe = True
    elif sharpness < 100:
        issues.append("The image is slightly soft; fine details may be unclear.")
    if brightness < 50:
        issues.append("The image is too dark. Take the photo in daylight.")
        severe = True
    elif brightness > 215 or over > 25:
        issues.append("The image is overexposed. Avoid direct glare on the leaves.")
        severe = severe or over > 40
    if contrast < 18:
        issues.append("Very low contrast; colours may not be reliable.")

    rating = "poor" if severe else ("acceptable" if issues else "good")
    return {
        "width": int(w), "height": int(h), "megapixels": round(w * h / 1e6, 2),
        "sharpness": round(sharpness, 1), "brightness": round(brightness, 1), "contrast": round(contrast, 1),
        "overexposed_pct": round(over, 1), "underexposed_pct": round(under, 1),
        "rating": rating, "usable": not severe, "issues": issues,
    }


def _mask(hsv: np.ndarray, bounds) -> np.ndarray:
    return cv2.inRange(hsv, np.array(bounds[0], dtype=np.uint8), np.array(bounds[1], dtype=np.uint8))


def segment_plant(bgr: np.ndarray) -> Dict[str, np.ndarray]:
    """Plant region = green / yellow leaf tissue with enclosed gaps filled.

    Brown pixels are only counted INSIDE that region, so bare soil around the plant is not
    mistaken for dry tissue. (Soil visible through small gaps between leaves still is – one
    reason why colour findings never get more than 'medium' confidence.)
    """
    # Median filter first: sensor noise and JPEG artefacts otherwise push single pixels in and out
    # of the colour ranges and break small spots apart.
    hsv = cv2.cvtColor(cv2.medianBlur(bgr, 5), cv2.COLOR_BGR2HSV)
    k = max(3, int(round(max(bgr.shape[:2]) / 200)) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    green = cv2.morphologyEx(_mask(hsv, GREEN), cv2.MORPH_OPEN, kernel)
    yellow = cv2.morphologyEx(_mask(hsv, YELLOW), cv2.MORPH_OPEN, kernel)
    leafy = cv2.bitwise_or(green, yellow)
    closed = cv2.morphologyEx(leafy, cv2.MORPH_CLOSE,
                              cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 3, k * 3)))
    region = np.zeros_like(closed)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_area = 0.004 * closed.size
    for contour in contours:
        if cv2.contourArea(contour) >= min_area:
            cv2.drawContours(region, [contour], -1, 255, thickness=cv2.FILLED)
    return {"hsv": hsv, "region": region, "green": cv2.bitwise_and(green, region),
            "yellow": cv2.bitwise_and(yellow, region),
            "brown": cv2.bitwise_and(_mask(hsv, BROWN), region),
            "pale": cv2.bitwise_and(_mask(hsv, PALE), region), "kernel": kernel}


def _severity(value: float, mild: float, moderate: float, marked: float) -> str:
    if value >= marked:
        return "marked"
    if value >= moderate:
        return "moderate"
    if value >= mild:
        return "mild"
    return "none"


def _count_blobs(mask: np.ndarray, region_area: float, lo: float, hi: float) -> int:
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    areas = stats[1:, cv2.CC_STAT_AREA] if count > 1 else np.array([])
    return int(np.sum((areas >= lo * region_area) & (areas <= hi * region_area)))


def _count_holes(seg: Dict[str, np.ndarray], region_area: float) -> int:
    """Gaps enclosed by leaf tissue that are neither green, yellow nor brown
    (dark or background-coloured openings: possible feeding damage)."""
    tissue = cv2.bitwise_or(cv2.bitwise_or(seg["green"], seg["yellow"]), seg["brown"])
    gaps = cv2.bitwise_and(seg["region"], cv2.bitwise_not(tissue))
    gaps = cv2.morphologyEx(gaps, cv2.MORPH_OPEN, seg["kernel"])
    return _count_blobs(gaps, region_area, 0.0004, 0.03)


def visual_characteristics(bgr: np.ndarray) -> Dict:
    """Descriptive colour / shape statistics of the plant region (not a classification)."""
    small = _resize(bgr)
    seg = segment_plant(small)
    region = seg["region"]
    area = float(np.count_nonzero(region))
    if area == 0:
        return {"plant_coverage_pct": 0.0}
    hsv = seg["hsv"]
    pixels = hsv[region > 0]
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 60, 150)
    contours, _ = cv2.findContours(region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    largest = max(contours, key=cv2.contourArea)
    (_, _), (rw, rh), _ = cv2.minAreaRect(largest)
    elongation = max(rw, rh) / max(1.0, min(rw, rh))
    hull_area = cv2.contourArea(cv2.convexHull(largest))
    return {
        "plant_coverage_pct": round(area / region.size * 100.0, 1),
        "mean_hue_deg": round(float(np.median(pixels[:, 0])) * 2.0, 1),
        "mean_saturation_pct": round(float(pixels[:, 1].mean()) / 255.0 * 100.0, 1),
        "mean_brightness_pct": round(float(pixels[:, 2].mean()) / 255.0 * 100.0, 1),
        "edge_density_pct": round(float((edges[region > 0] > 0).mean() * 100.0), 1),
        "largest_region_elongation": round(float(elongation), 2),
        "largest_region_solidity": round(float(cv2.contourArea(largest) / hull_area), 2) if hull_area else None,
    }


def analyze_health(bgr: np.ndarray) -> Dict:
    """Full health-screening report for one image (BGR array as read by OpenCV)."""
    if bgr is None or bgr.ndim != 3 or bgr.shape[2] != 3:
        raise ValueError("Expected a colour image (H x W x 3)")
    quality = assess_image_quality(bgr)
    small = _resize(bgr)
    seg = segment_plant(small)
    region = seg["region"]
    region_area = float(np.count_nonzero(region))
    coverage = region_area / region.size * 100.0

    report: Dict = {
        "analyzer_version": ANALYZER_VERSION, "image_quality": quality,
        "plant_coverage_pct": round(coverage, 1), "observations": [], "possible_concerns": [],
        "next_steps": [], "disclaimer": DISCLAIMER,
    }
    if coverage < 5.0:
        report.update(overall="unknown", overall_confidence="low", metrics={},
                      summary="Too little plant material was found in the image to assess crop health.")
        report["next_steps"] = ["Retake the photo closer to the crop so that leaves fill most of the frame."]
        return report

    def pct(mask: np.ndarray) -> float:
        return float(np.count_nonzero(mask)) / region_area * 100.0

    yellow_pct, brown_pct, pale_pct = pct(seg["yellow"]), pct(seg["brown"]), pct(seg["pale"])
    brown_open = cv2.morphologyEx(seg["brown"], cv2.MORPH_OPEN, seg["kernel"])
    spots = _count_blobs(brown_open, region_area, 0.0002, 0.02)
    holes = _count_holes(seg, region_area)
    metrics = {
        "green_pct": round(pct(seg["green"]), 1), "yellow_pct": round(yellow_pct, 1),
        "brown_pct": round(brown_pct, 1), "pale_pct": round(pale_pct, 1),
        "brown_spot_count": spots, "hole_count": holes,
    }

    base_conf = {"good": "medium", "acceptable": "medium", "poor": "low"}[quality["rating"]]
    if coverage < 15.0:
        base_conf = "low"

    green_share = pct(seg["green"])
    if green_share < 30.0:
        base_conf = "low"  # mostly non-green region: colours are hard to attribute to leaf tissue

    def conf(strong: bool) -> str:
        # Colour-threshold findings never exceed 'medium' confidence.
        return base_conf if strong else "low"

    observations: List[Dict] = []
    sev = _severity(yellow_pct, 3.0, 10.0, 25.0)
    if sev != "none":
        observations.append({
            "type": "yellowing", "label": "Leaf yellowing", "severity": sev,
            "affected_area_pct": round(yellow_pct, 1), "confidence": conf(yellow_pct >= 10.0),
            "description": f"About {yellow_pct:.0f} % of the visible plant area appears yellow.",
        })
    sev = _severity(brown_pct, 1.5, 5.0, 15.0)
    if sev != "none":
        observations.append({
            "type": "browning", "label": "Brown / dry tissue", "severity": sev,
            "affected_area_pct": round(brown_pct, 1), "confidence": conf(brown_pct >= 5.0),
            "description": f"About {brown_pct:.0f} % of the plant area appears brown (dry or dead tissue, "
                           "or soil visible between leaves).",
        })
    if spots >= 5 and brown_pct >= 0.5:
        observations.append({
            "type": "brown_spots", "label": "Discrete brown spots",
            "severity": _severity(float(spots), 5, 15, 40), "affected_area_pct": round(brown_pct, 1),
            "confidence": conf(spots >= 15), "count": spots,
            "description": f"{spots} separate brown spots were detected on the leaf area.",
        })
    sev = _severity(pale_pct, 4.0, 10.0, 25.0)
    if sev != "none":
        observations.append({
            "type": "pale_patches", "label": "Pale or whitish patches", "severity": sev,
            "affected_area_pct": round(pale_pct, 1), "confidence": "low",
            "description": f"About {pale_pct:.0f} % of the plant area is pale / whitish. Glare and "
                           "reflections can look the same in a photo.",
        })
    if holes >= 3:
        observations.append({
            "type": "holes", "label": "Holes or gaps in the leaf area",
            "severity": _severity(float(holes), 3, 8, 20), "affected_area_pct": None, "confidence": "low",
            "count": holes,
            "description": f"{holes} gaps enclosed by leaf tissue were found. Overlapping leaves and "
                           "shadows can produce similar shapes.",
        })

    concerns = {
        "yellowing": "Yellowing can be associated with nutrient deficiency (for example nitrogen), "
                     "over- or under-watering, root problems or natural ageing of older leaves.",
        "browning": "Brown or dry tissue can result from water stress, heat or sun scorch, fertiliser "
                    "burn, or advanced leaf disease.",
        "brown_spots": "Scattered brown spots are a common visible sign of fungal or bacterial leaf-spot "
                       "problems, but can also come from spray damage or insect feeding.",
        "pale_patches": "Pale or whitish patches may indicate powdery growth on the leaf surface, "
                        "sucking-insect damage or simply light reflection.",
        "holes": "Holes inside leaves may indicate chewing insects (caterpillars, beetles) or mechanical "
                 "damage such as hail.",
    }
    steps = {
        "yellowing": "Check whether yellowing starts on old or young leaves and whether it follows the "
                     "veins; compare soil moisture history and recent fertiliser applications.",
        "browning": "Inspect leaf edges and tips, check soil moisture at root depth and recent heat or "
                    "spray events.",
        "brown_spots": "Look at several plants: note spot shape, any yellow halo or rings, and the "
                       "underside of leaves. Photograph a single leaf close-up for an agronomist.",
        "pale_patches": "Rub the patch gently: powder that wipes off, webbing or tiny insects on the "
                        "underside are useful clues.",
        "holes": "Inspect the underside of leaves and the soil surface early in the morning for insects "
                 "or droppings.",
    }
    for obs in observations:
        report["possible_concerns"].append({"related_to": obs["type"], "text": concerns[obs["type"]],
                                            "confidence": "low"})
        report["next_steps"].append(steps[obs["type"]])

    ranks = {"none": 0, "mild": 1, "moderate": 2, "marked": 3}
    worst = max((ranks[o["severity"]] for o in observations if o["confidence"] != "low"), default=0)
    worst_any = max((ranks[o["severity"]] for o in observations), default=0)
    if worst >= 2:
        overall = "possible_concern"
    elif worst_any >= 1:
        overall = "needs_attention"
    else:
        overall = "no_visible_issues"
    if not observations:
        report["next_steps"].append("No action needed from this image. Keep monitoring with regular photos.")
    if not quality["usable"]:
        report["next_steps"].insert(0, "Retake the photo: " + " ".join(quality["issues"]))
    report["next_steps"].append("Compare with a new photo of the same plants in 3-5 days to see whether "
                                "the symptoms spread.")

    summaries = {
        "no_visible_issues": "No visible symptoms were detected in this image.",
        "needs_attention": "Some visible symptoms were detected that are worth a closer look in the field.",
        "possible_concern": "Clear visible symptoms were detected. An in-field inspection is recommended.",
    }
    report.update(overall=overall, overall_confidence=base_conf, metrics=metrics,
                  observations=observations, summary=summaries[overall])
    return report


def decode_image(data: bytes) -> np.ndarray:
    """Decode JPEG / PNG / WebP bytes into a BGR array. Raises ValueError for invalid data."""
    array = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("The file is not a readable image")
    return image
