"""Intelligent irrigation decision engine + safety validation.

A pure function of its inputs (no database, no I/O) so that every rule is unit-tested
(backend/tests/test_decision_engine.py). It combines:

  1. current sensor readings          5. weather forecast
  2. the ML water prediction          6. irrigation history / today's consumption
  3. crop information (via the ML)    7. user-defined zone settings
  4. soil characteristics (via ML)    8. hardware safety constraints

Order of authority: SAFETY CHECKS > user limits > agronomic rules > ML suggestion.
The ML model can only *suggest* an amount; it can never widen a limit or skip a check.
The ESP32 re-validates every command against its own local rules (firmware/src/safety).
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import List, Optional

TRIGGERS = ("manual", "scheduled", "ai_auto")
MIN_USEFUL_LITRES = 0.5
MIN_USEFUL_DURATION_S = 5
CRITICAL_MOISTURE_FACTOR = 0.7  # below 70 % of the minimum threshold rain deferral is overridden
FALLBACK_TOPUP_FRACTION = 0.25  # of max_litres_per_event when the threshold fires without ML support
TIME_MARGIN = 1.25  # volume-driven runs: time limit = expected duration x 1.25 (backup stop)
VOLUME_MARGIN = 1.15  # time-driven runs: volume cap = expected volume x 1.15 (backup stop)


@dataclass
class ZoneLimits:
    moisture_min_pct: float = 30.0
    moisture_target_pct: float = 55.0
    max_duration_s: int = 900
    max_litres_per_event: float = 150.0
    max_daily_litres: float = 500.0
    min_tank_level_pct: float = 15.0
    min_interval_minutes: int = 60
    rain_defer_probability_pct: float = 60.0
    rain_defer_mm: float = 3.0
    flow_rate_lpm: float = 8.0


@dataclass
class DeviceState:
    assigned: bool = False
    online: bool = False
    reachable: bool = False
    estop_active: bool = False
    pump_on: bool = False
    soil_sensor_ok: bool = True
    tank_sensor_ok: bool = True
    flow_sensor_ok: bool = True


@dataclass
class SensorSnapshot:
    soil_moisture_pct: Optional[float] = None
    tank_level_pct: Optional[float] = None
    rain_detected: Optional[bool] = None
    age_s: Optional[float] = None  # None = no reading at all


@dataclass
class WeatherOutlook:
    available: bool = False
    rain_probability_24h_pct: Optional[float] = None
    rain_forecast_24h_mm: Optional[float] = None


@dataclass
class PredictionSummary:
    available: bool = False
    irrigation_required: bool = False
    water_litres: float = 0.0
    confidence: str = "low"
    model_version: str = ""
    prediction_id: Optional[str] = None


@dataclass
class UsageState:
    litres_today: float = 0.0
    minutes_since_last_irrigation: Optional[float] = None
    irrigation_active: bool = False


@dataclass
class IrrigationRequest:
    trigger: str = "manual"
    duration_s: Optional[int] = None
    litres: Optional[float] = None


@dataclass
class SafetyCheck:
    """One validation step. A failed check stops the run only when ``blocking`` is True;
    non-blocking failures are warnings shown to the user (manual override)."""

    name: str
    passed: bool
    detail: str
    blocking: bool = True


@dataclass
class Decision:
    trigger: str
    action: str  # irrigate | skip | defer | blocked
    approved: bool
    duration_s: int = 0  # hard time limit sent to the controller
    litres: float = 0.0  # planned amount
    litres_cap: float = 0.0  # hard volume limit sent to the controller
    summary: str = ""
    reasons: List[str] = field(default_factory=list)
    checks: List[SafetyCheck] = field(default_factory=list)
    prediction_id: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def failed_checks(self) -> List[SafetyCheck]:
        return [c for c in self.checks if not c.passed and c.blocking]


def _litres_for(duration_s: float, flow_lpm: float) -> float:
    return duration_s * flow_lpm / 60.0


def _duration_for(litres: float, flow_lpm: float) -> int:
    return int(math.ceil(litres / flow_lpm * 60.0))


def decide(
    request: IrrigationRequest,
    limits: ZoneLimits,
    device: DeviceState,
    sensors: SensorSnapshot,
    weather: WeatherOutlook,
    prediction: PredictionSummary,
    usage: UsageState,
    sensor_stale_after_s: float = 600.0,
) -> Decision:
    if request.trigger not in TRIGGERS:
        raise ValueError(f"Unknown trigger '{request.trigger}'")
    automatic = request.trigger in ("scheduled", "ai_auto")
    decision = Decision(trigger=request.trigger, action="skip", approved=False,
                        prediction_id=prediction.prediction_id)
    reasons = decision.reasons
    fresh = sensors.age_s is not None and sensors.age_s <= sensor_stale_after_s
    moisture = sensors.soil_moisture_pct if fresh else None

    # ------------------------------------------------------------------ 1. how much water?
    litres = 0.0
    if request.trigger == "manual":
        if request.litres:
            litres = float(request.litres)
        else:
            duration = request.duration_s or min(300, limits.max_duration_s)
            litres = _litres_for(duration, limits.flow_rate_lpm)
        reasons.append("Manual request from the dashboard.")
    elif request.trigger == "scheduled":
        duration = request.duration_s or min(300, limits.max_duration_s)
        litres = _litres_for(duration, limits.flow_rate_lpm)
        reasons.append("Scheduled irrigation is due.")
        if moisture is not None and moisture >= limits.moisture_target_pct:
            decision.summary = (f"Schedule skipped: soil moisture {moisture:.0f} % is already at or "
                                f"above the target of {limits.moisture_target_pct:.0f} %.")
            reasons.append(decision.summary)
            return decision
    else:  # ai_auto
        if moisture is None:
            litres = 0.0  # resolved by the sensor checks below (blocked)
        elif moisture >= limits.moisture_target_pct:
            decision.summary = (f"No irrigation: soil moisture {moisture:.0f} % is at or above the "
                                f"target of {limits.moisture_target_pct:.0f} %.")
            reasons.append(decision.summary)
            return decision
        elif prediction.available and prediction.irrigation_required and prediction.water_litres > 0:
            litres = prediction.water_litres
            reasons.append(
                f"ML model {prediction.model_version or ''} predicts a requirement of "
                f"{prediction.water_litres:.1f} L (confidence: {prediction.confidence})."
            )
            if moisture < limits.moisture_min_pct:
                reasons.append(f"Soil moisture {moisture:.0f} % is below the minimum threshold of "
                               f"{limits.moisture_min_pct:.0f} %.")
        elif moisture < limits.moisture_min_pct:
            litres = FALLBACK_TOPUP_FRACTION * limits.max_litres_per_event
            reasons.append(
                f"Soil moisture {moisture:.0f} % is below the minimum threshold of "
                f"{limits.moisture_min_pct:.0f} % but no ML requirement is available; applying a "
                f"conservative top-up of {litres:.0f} L."
            )
        else:
            why = ("the ML model predicts no irrigation requirement" if prediction.available
                   else "no ML prediction is available")
            decision.summary = (f"No irrigation: soil moisture {moisture:.0f} % is within the configured "
                                f"range and {why}.")
            reasons.append(decision.summary)
            return decision

    # ------------------------------------------------------------------ 2. rain deferral
    checks = decision.checks
    if sensors.rain_detected and fresh:
        checks.append(SafetyCheck("rain_sensor", False,
                                  "Rain is currently detected by the rain sensor.", blocking=automatic))
        if automatic:
            decision.action = "defer"
            decision.summary = "Deferred: it is raining at the field."
            reasons.append(decision.summary)
            return decision
    if automatic and weather.available:
        prob = weather.rain_probability_24h_pct or 0.0
        amount = weather.rain_forecast_24h_mm or 0.0
        rain_expected = prob >= limits.rain_defer_probability_pct and amount >= limits.rain_defer_mm
        critical = moisture is not None and moisture < limits.moisture_min_pct * CRITICAL_MOISTURE_FACTOR
        if rain_expected and not critical:
            decision.action = "defer"
            decision.summary = (f"Deferred: {amount:.1f} mm of rain is forecast in the next 24 h "
                                f"(probability {prob:.0f} %).")
            reasons.append(decision.summary)
            checks.append(SafetyCheck("rain_forecast", False, decision.summary, blocking=True))
            return decision
        if rain_expected and critical:
            reasons.append("Rain is forecast, but soil moisture is critically low so irrigation "
                           "is not deferred.")
        checks.append(SafetyCheck("rain_forecast", True,
                                  f"Forecast: {amount:.1f} mm, probability {prob:.0f} % in 24 h."))
    elif automatic:
        checks.append(SafetyCheck("rain_forecast", True,
                                  "No weather forecast available; rain deferral not applied.",
                                  blocking=False))

    # ------------------------------------------------------------------ 3. safety validation
    checks.append(SafetyCheck("device_assigned", device.assigned,
                              "A controller is assigned to this zone." if device.assigned
                              else "No ESP32 controller is assigned to this zone."))
    checks.append(SafetyCheck("device_online", device.online and device.reachable,
                              "Controller is online." if device.online and device.reachable
                              else "Controller is offline or unreachable."))
    checks.append(SafetyCheck("emergency_stop", not device.estop_active,
                              "Emergency stop is not active." if not device.estop_active
                              else "Emergency stop is active. Clear it before irrigating."))
    busy = usage.irrigation_active or device.pump_on
    checks.append(SafetyCheck("no_active_irrigation", not busy,
                              "No irrigation is currently running." if not busy
                              else "An irrigation run is already in progress."))

    if sensors.age_s is None:
        checks.append(SafetyCheck("sensor_data_fresh", False,
                                  "No sensor reading has been received from this zone.",
                                  blocking=automatic))
    else:
        checks.append(SafetyCheck(
            "sensor_data_fresh", fresh,
            f"Latest reading is {sensors.age_s:.0f} s old (limit {sensor_stale_after_s:.0f} s).",
            blocking=automatic))

    if request.trigger == "ai_auto":
        soil_ok = device.soil_sensor_ok and moisture is not None
        checks.append(SafetyCheck("soil_sensor", soil_ok,
                                  "Soil-moisture sensor is healthy." if soil_ok
                                  else "Soil-moisture sensor is faulty or has no valid value; "
                                       "automatic irrigation needs it."))

    tank = sensors.tank_level_pct if fresh else None
    if tank is None or not device.tank_sensor_ok:
        checks.append(SafetyCheck(
            "tank_level", False,
            "Tank level is unknown" + (" (blocked in automatic modes)." if automatic else
                                       "; the controller's dry-run protection remains active."),
            blocking=automatic))
    else:
        ok = tank >= limits.min_tank_level_pct
        checks.append(SafetyCheck("tank_level", ok,
                                  f"Tank level {tank:.0f} % (minimum {limits.min_tank_level_pct:.0f} %)."))

    if request.trigger == "ai_auto":
        since = usage.minutes_since_last_irrigation
        ok = since is None or since >= limits.min_interval_minutes
        checks.append(SafetyCheck(
            "min_interval", ok,
            "Minimum interval since the last irrigation is respected." if ok else
            f"Last irrigation ended {since:.0f} min ago (minimum interval "
            f"{limits.min_interval_minutes} min) – waiting for the water to infiltrate."))

    remaining_today = limits.max_daily_litres - usage.litres_today
    checks.append(SafetyCheck(
        "daily_water_limit", remaining_today >= MIN_USEFUL_LITRES,
        f"{usage.litres_today:.0f} L used today of the {limits.max_daily_litres:.0f} L daily limit."))

    # ------------------------------------------------------------------ 4. clamp to limits
    # Time-driven requests (manual with a duration, schedules) stop on time; the volume cap gets a
    # margin. Volume-driven requests (manual litres, AI) stop on the measured volume; the time
    # limit gets a margin and acts as the backup stop.
    time_driven = request.trigger == "scheduled" or (request.trigger == "manual" and not request.litres)
    requested_litres = litres
    allowed = min(litres, limits.max_litres_per_event, max(0.0, remaining_today))
    if time_driven:
        duration = min(_duration_for(allowed, limits.flow_rate_lpm), limits.max_duration_s) if allowed > 0 else 0
        litres = min(allowed, _litres_for(duration, limits.flow_rate_lpm))
        litres_cap = min(limits.max_litres_per_event, max(0.0, remaining_today), litres * VOLUME_MARGIN)
    else:
        litres = min(allowed, _litres_for(limits.max_duration_s, limits.flow_rate_lpm))
        duration = min(limits.max_duration_s,
                       int(math.ceil(_duration_for(litres, limits.flow_rate_lpm) * TIME_MARGIN))) if litres > 0 else 0
        litres_cap = litres
    if litres < requested_litres - 0.05:
        reasons.append(f"Amount reduced from {requested_litres:.1f} L to {litres:.1f} L by the zone "
                       "limits (per-event volume, daily volume or maximum duration).")

    failed = decision.failed_checks
    if failed:
        decision.action = "blocked"
        decision.summary = "Blocked by safety checks: " + " ".join(c.detail for c in failed)
        reasons.append(decision.summary)
        return decision

    if litres < MIN_USEFUL_LITRES or duration < MIN_USEFUL_DURATION_S:
        decision.summary = "No irrigation: the remaining allowed amount is too small to be useful."
        reasons.append(decision.summary)
        return decision

    decision.action = "irrigate"
    decision.approved = True
    decision.litres = round(litres, 1)
    decision.litres_cap = round(litres_cap, 1)
    decision.duration_s = int(duration)
    decision.summary = f"Irrigate {decision.litres:.1f} L for up to {decision.duration_s} s."
    return decision
