"""SIMULATED ESP32 irrigation controller (MOCK MODE – never real data).

Speaks exactly the MQTT contract of the real firmware (telemetry / status / ack / alerts,
commands) and mirrors its local safety rules, so the whole cloud path can be developed,
demonstrated and tested without hardware. Everything it publishes carries ``"sim": true``
and is stored and displayed as simulated.

Soil physics is accelerated by ``time_scale`` so that drying and wetting are visible in a
demo; water volumes (litres, L/min) are always real-time values.
"""
from __future__ import annotations

import math
import queue
import random
import threading
import time
from collections import deque
from typing import Callable, Optional

from ai_engine.data_processing.agronomy import get_soil

Publish = Callable[[str, dict], None]

# Compile-time hard caps of the real firmware (firmware/include/config.h) – config cannot exceed them.
HARD_MAX_DURATION_S = 1800
HARD_MAX_LITRES = 500.0
DRY_RUN_GRACE_S = 10.0
NO_FLOW_LPM = 0.3
STATUS_INTERVAL_S = 30.0
ROOT_DEPTH_M = 0.3


class SimulatedDevice:
    FIRMWARE = "sim-1.0.0"

    def __init__(self, device_uid: str, publish: Publish, *, farm_id: Optional[str] = None,
                 zone_id: Optional[str] = None, area_m2: float = 50.0, soil_type: str = "loam",
                 flow_lpm: float = 8.0, time_scale: float = 60.0, tank_litres: float = 400.0,
                 seed: Optional[int] = None, utc_offset_h: float = 5.5) -> None:
        self.device_uid = device_uid
        self._publish = publish
        self.farm_id, self.zone_id = farm_id, zone_id
        self.area_m2 = max(1.0, area_m2)
        self.soil = get_soil(soil_type)
        self.nominal_flow = flow_lpm
        self.time_scale = time_scale
        self.tank_litres = tank_litres
        self.utc_offset_h = utc_offset_h
        self._rng = random.Random(seed)
        self._lock = threading.RLock()
        self._commands: "queue.Queue[dict]" = queue.Queue()
        self._seen = deque(maxlen=64)
        self._booted = time.time()
        self._last_tick: Optional[float] = None
        self._last_status = 0.0
        self._now = time.time()  # simulation clock; advanced by tick() so tests can drive time

        fc_pct = self.soil.field_capacity / self.soil.saturation * 100.0
        wp_pct = self.soil.wilting_point / self.soil.saturation * 100.0
        self.fc_pct, self.wp_pct = fc_pct, wp_pct
        self.moisture = self._rng.uniform(wp_pct + 0.45 * (fc_pct - wp_pct), fc_pct - 2.0)
        self.tank_pct = self._rng.uniform(70.0, 95.0)
        self.total_litres = 0.0
        self.flow = 0.0
        self.pump = False
        self.valve = False
        self.estop = False
        self.rain = False
        self._rain_left_s = 0.0
        self.seq = 0

        # limits pushed by the cloud (set_config) – mirrors firmware/src/storage/ConfigStore
        self.cfg = {"max_duration_s": 900.0, "max_litres": 150.0, "min_tank_pct": 15.0}
        # active run
        self._run: Optional[dict] = None
        # fault injection (demo / tests)
        self.faults = {"flow_blocked": False, "soil_sensor_fault": False}

    # ------------------------------------------------------------------ inbound
    def enqueue_command(self, payload: dict) -> None:
        self._commands.put(payload)

    def inject(self, *, soil_moisture: Optional[float] = None, tank_level: Optional[float] = None,
               rain: Optional[bool] = None, flow_blocked: Optional[bool] = None,
               soil_sensor_fault: Optional[bool] = None) -> None:
        """Force a condition (used by demos and tests to exercise the safety paths)."""
        with self._lock:
            if soil_moisture is not None:
                self.moisture = min(100.0, max(0.0, soil_moisture))
            if tank_level is not None:
                self.tank_pct = min(100.0, max(0.0, tank_level))
            if rain is not None:
                self.rain = rain
                self._rain_left_s = 1e9 if rain else 0.0
            if flow_blocked is not None:
                self.faults["flow_blocked"] = flow_blocked
            if soil_sensor_fault is not None:
                self.faults["soil_sensor_fault"] = soil_sensor_fault
                self._last_status = 0.0  # report the health change immediately

    # ------------------------------------------------------------------ outbound helpers
    def _ack(self, command_id: str, status: str, reason: Optional[str] = None, **extra) -> None:
        payload = {"command_id": command_id, "device_id": self.device_uid, "status": status,
                   "ts": int(self._now)}
        if reason:
            payload["reason"] = reason
        payload.update({k: v for k, v in extra.items() if v is not None})
        self._publish("ack", payload)

    def _alert(self, code: str, severity: str, message: str, value: Optional[float] = None) -> None:
        payload = {"device_id": self.device_uid, "code": code, "severity": severity, "message": message,
                   "ts": int(self._now)}
        if value is not None:
            payload["value"] = round(value, 2)
        self._publish("alerts", payload)

    def publish_status(self, state: str = "online") -> None:
        self._publish("status", {
            "device_id": self.device_uid, "state": state, "fw": self.FIRMWARE, "ip": "127.0.0.1",
            "rssi": -50 - self._rng.randint(0, 12), "uptime_s": int(time.time() - self._booted),
            "sensors": {"soil": "fault" if self.faults["soil_sensor_fault"] else "ok", "dht": "ok",
                        "bh1750": "ok", "rain": "ok", "flow": "ok", "tank": "ok"},
            "mode": "cloud", "estop": self.estop, "pump": self.pump, "sim": True, "ts": int(time.time()),
        })
        self._last_status = time.time()

    # ------------------------------------------------------------------ commands (local safety rules)
    def _stop_run(self, reason: str) -> None:
        run, self._run = self._run, None
        self.pump = False
        self.valve = False
        self.flow = 0.0
        if run is not None:
            self._ack(run["command_id"], "completed", reason, litres=round(run["litres"], 2),
                      duration_s=int(self._now - run["started"]))

    def _handle(self, cmd: dict) -> None:
        command_id = str(cmd.get("command_id", ""))
        kind = cmd.get("type")
        now = self._now
        if not command_id or not kind:
            return
        if command_id in self._seen:
            return  # duplicate delivery (QoS 1): already handled
        self._seen.append(command_id)
        if cmd.get("expires_at") and now > float(cmd["expires_at"]):
            self._ack(command_id, "rejected", "expired")
            return

        if kind == "pump_on":
            duration = float(cmd.get("duration_s") or 0)
            litres = float(cmd.get("max_litres") or self.cfg["max_litres"])
            if self.estop:
                return self._ack(command_id, "rejected", "estop")
            if self._run is not None:
                return self._ack(command_id, "rejected", "busy")
            if duration <= 0:
                return self._ack(command_id, "rejected", "invalid_duration")
            if self.tank_pct < self.cfg["min_tank_pct"]:
                self._alert("TANK_LOW", "critical", "Pump start refused: tank below minimum level",
                            self.tank_pct)
                return self._ack(command_id, "rejected", "tank_low")
            duration = min(duration, self.cfg["max_duration_s"], HARD_MAX_DURATION_S)
            litres = min(litres, self.cfg["max_litres"], HARD_MAX_LITRES)
            self._run = {"command_id": command_id, "started": now, "duration": duration,
                         "max_litres": litres, "litres": 0.0, "no_flow_since": None}
            self.pump = True
            self.valve = True
            self._ack(command_id, "accepted")
        elif kind == "pump_off":
            if self._run is not None:
                self._stop_run("command")
            self.pump = self.valve = False
            self._ack(command_id, "completed")
        elif kind == "emergency_stop":
            if self._run is not None:
                self._stop_run("estop")
            self.pump = self.valve = False
            self.estop = True
            self._ack(command_id, "completed")
            self.publish_status()
        elif kind == "clear_emergency_stop":
            self.estop = False
            self._ack(command_id, "completed")
            self.publish_status()
        elif kind == "set_config":
            config = cmd.get("config") or {}
            if "max_duration_s" in config:
                self.cfg["max_duration_s"] = min(HARD_MAX_DURATION_S, max(10.0, float(config["max_duration_s"])))
            if "max_litres" in config:
                self.cfg["max_litres"] = min(HARD_MAX_LITRES, max(1.0, float(config["max_litres"])))
            if "min_tank_pct" in config:
                self.cfg["min_tank_pct"] = min(100.0, max(0.0, float(config["min_tank_pct"])))
            self._ack(command_id, "completed")
        elif kind in ("valve_open", "valve_close"):
            if kind == "valve_open" and self.estop:
                return self._ack(command_id, "rejected", "estop")
            self.valve = kind == "valve_open"
            self._ack(command_id, "completed")
        else:
            self._ack(command_id, "rejected", "unknown_command")

    # ------------------------------------------------------------------ physics + safety monitor
    def _environment(self, now: float) -> tuple[float, float, float]:
        hour = ((now / 3600.0) + self.utc_offset_h) % 24.0
        temp = 26.0 + 7.0 * math.sin((hour - 9.0) / 24.0 * 2.0 * math.pi) + self._rng.gauss(0, 0.2)
        humidity = min(98.0, max(20.0, 62.0 - 2.2 * (temp - 26.0) + self._rng.gauss(0, 1.0)
                                 + (15.0 if self.rain else 0.0)))
        daylight = max(0.0, math.sin((hour - 6.0) / 12.0 * math.pi))
        light = max(0.0, 65000.0 * daylight * (0.35 if self.rain else 1.0) + self._rng.gauss(0, 150.0))
        return temp, humidity, light

    def tick(self, now: Optional[float] = None) -> dict:
        """Advance the simulation and publish one telemetry message. Returns the payload."""
        with self._lock:
            now = now if now is not None else time.time()
            self._now = now
            dt = 0.0 if self._last_tick is None else max(0.0, min(60.0, now - self._last_tick))
            self._last_tick = now
            while True:
                try:
                    self._handle(self._commands.get_nowait())
                except queue.Empty:
                    break

            sim_dt = dt * self.time_scale
            temp, humidity, light = self._environment(now)
            per_mm = 1.0 / (1000.0 * ROOT_DEPTH_M) / self.soil.saturation * 100.0  # % per mm of water

            # evapotranspiration
            et_mm_h = 0.25 * max(0.2, (temp - 10.0) / 20.0) * (1.0 if light > 500 else 0.25)
            self.moisture -= et_mm_h * sim_dt / 3600.0 * per_mm

            # rain (rare, a few simulated hours long)
            if self._rain_left_s <= 0 and self._rng.random() < 0.004 * sim_dt / 3600.0:
                self._rain_left_s = self._rng.uniform(1800.0, 7200.0)
            if self._rain_left_s > 0:
                self.rain = True
                self._rain_left_s -= sim_dt
                self.moisture += 2.5 * sim_dt / 3600.0 * per_mm
                if self._rain_left_s <= 0:
                    self.rain = False

            # pump / flow
            self.flow = 0.0
            if self.pump and self._run is not None:
                if not self.faults["flow_blocked"] and self.tank_pct > 0.5:
                    self.flow = self.nominal_flow * self._rng.uniform(0.95, 1.05)
                litres = self.flow * dt / 60.0
                self._run["litres"] += litres
                self.total_litres += litres
                self.tank_pct = max(0.0, self.tank_pct - litres / self.tank_litres * 100.0)
                self.moisture += litres * self.time_scale / self.area_m2 * per_mm

                run = self._run
                if self.flow < NO_FLOW_LPM:
                    run["no_flow_since"] = run["no_flow_since"] or now
                else:
                    run["no_flow_since"] = None
                if run["no_flow_since"] and now - run["no_flow_since"] >= DRY_RUN_GRACE_S:
                    self._alert("DRY_RUN", "critical", "Pump stopped: no water flow detected", self.flow)
                    self._stop_run("dry_run")
                elif self.tank_pct < self.cfg["min_tank_pct"]:
                    self._alert("TANK_LOW", "critical", "Pump stopped: tank below minimum level",
                                self.tank_pct)
                    self._stop_run("tank_low")
                elif run["litres"] >= run["max_litres"]:
                    self._stop_run("volume")
                elif now - run["started"] >= run["duration"]:
                    self._stop_run("duration")

            # drainage above field capacity, physical bounds
            if self.moisture > self.fc_pct:
                self.moisture -= (self.moisture - self.fc_pct) * min(1.0, sim_dt / 7200.0)
            self.moisture = min(100.0, max(self.wp_pct * 0.8, self.moisture))

            self.seq += 1
            payload = {
                "v": 1, "device_id": self.device_uid, "farm_id": self.farm_id, "zone_id": self.zone_id,
                "ts": int(now), "seq": self.seq,
                "soil_moisture": None if self.faults["soil_sensor_fault"]
                else round(min(100.0, max(0.0, self.moisture + self._rng.gauss(0, 0.25))), 1),
                "temperature": round(temp, 1), "humidity": round(humidity, 1), "light": round(light),
                "rain": self.rain, "rain_level": 70.0 if self.rain else 0.0,
                "flow_lpm": round(self.flow, 2), "total_litres": round(self.total_litres, 2),
                "tank_level": round(self.tank_pct, 1), "pump": self.pump, "valve": self.valve,
                "buffered": False, "sim": True,
            }
            if time.time() - self._last_status >= STATUS_INTERVAL_S:
                self.publish_status()
            self._publish("telemetry", payload)
            return payload
