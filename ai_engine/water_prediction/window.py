"""Recommend when to irrigate within the next ~36 hours.

Rules (agronomic practice): irrigate in the early morning (05-09 h) or in the evening
(17-20 h) when evaporation and wind losses are lowest, avoid hours with likely rain, and
irrigate immediately when the crop is close to permanent stress.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List, Optional

MORNING_HOURS = (5, 6, 7, 8)
EVENING_HOURS = (17, 18, 19)
MAX_RAIN_PROBABILITY = 50.0
MAX_WIND_MS = 6.0


def recommend_window(hourly: List[dict], now: datetime, duration_s: int, urgent: bool = False,
                     utc_offset_hours: float = 5.5) -> dict:
    """Return {"start", "end", "reason"} (UTC datetimes).

    ``hourly`` entries come from the weather service: time (ISO, UTC), local_hour,
    precipitation_probability_pct, wind_ms, et0_mm. Without forecast data the next early
    morning is recommended.
    """
    length = timedelta(seconds=max(int(duration_s), 1800))
    if urgent:
        return {"start": now, "end": now + length,
                "reason": "Soil water is close to the stress limit – irrigate as soon as possible."}

    candidates = []
    for entry in hourly or []:
        try:
            start = datetime.fromisoformat(entry["time"])
        except (KeyError, TypeError, ValueError):
            continue
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if start < now or start > now + timedelta(hours=36):
            continue
        hour = entry.get("local_hour")
        if hour not in MORNING_HOURS and hour not in EVENING_HOURS:
            continue
        prob = entry.get("precipitation_probability_pct") or 0.0
        wind = entry.get("wind_ms") or 0.0
        if prob >= MAX_RAIN_PROBABILITY or wind >= MAX_WIND_MS:
            continue
        candidates.append((start, hour, prob, wind, entry.get("et0_mm")))

    if candidates:
        start, hour, prob, wind, et0 = min(candidates, key=lambda c: c[0])
        period = "Early morning" if hour in MORNING_HOURS else "Evening"
        detail = f"rain probability {prob:.0f} %, wind {wind:.1f} m/s"
        if et0 is not None:
            detail += f", ET0 {et0:.2f} mm/h"
        return {"start": start, "end": start + length,
                "reason": f"{period}: evaporation and wind losses are low ({detail})."}

    # No usable forecast: next 06:00 local time.
    local_now = now + timedelta(hours=utc_offset_hours)
    local_start = local_now.replace(hour=6, minute=0, second=0, microsecond=0)
    if local_start <= local_now:
        local_start += timedelta(days=1)
    start = local_start - timedelta(hours=utc_offset_hours)
    reason = ("Next early morning (default – no suitable forecast hour was found)." if hourly else
              "Next early morning (default – no weather forecast available).")
    return {"start": start, "end": start + length, "reason": reason}


def is_urgent(depletion_mm: Optional[float], taw_mm: Optional[float]) -> bool:
    """True when more than 90 % of the total available water is depleted."""
    return bool(depletion_mm is not None and taw_mm and depletion_mm >= 0.9 * taw_mm)
