"""Runs the built-in simulated devices inside the backend process (SIMULATOR_ENABLED=true).

MOCK MODE ONLY. The manager attaches every device whose ``is_simulated`` flag is set to the
in-process transport and ticks them on a background thread. Real devices are never touched.
"""
from __future__ import annotations

import logging
import threading
from typing import Dict, Optional

from sqlalchemy import select

from app.config.settings import get_settings
from app.db.session import session_scope
from app.models import Device, Farm, Field, Zone
from app.mqtt.bus import get_bus

from .device import SimulatedDevice

log = logging.getLogger(__name__)


class SimulatorManager:
    def __init__(self) -> None:
        self._devices: Dict[str, SimulatedDevice] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------ device registry
    def attach(self, device_uid: str, *, farm_id: Optional[str] = None, zone_id: Optional[str] = None,
               area_m2: float = 50.0, soil_type: str = "loam", flow_lpm: float = 8.0) -> SimulatedDevice:
        bus = get_bus()
        with self._lock:
            existing = self._devices.get(device_uid)
            if existing is not None:
                existing.farm_id, existing.zone_id = farm_id, zone_id
                existing.area_m2, existing.nominal_flow = max(1.0, area_m2), flow_lpm
                return existing
            sim = SimulatedDevice(
                device_uid, lambda kind, payload, uid=device_uid: bus.local.publish_from_device(uid, kind, payload),
                farm_id=farm_id, zone_id=zone_id, area_m2=area_m2, soil_type=soil_type, flow_lpm=flow_lpm,
                time_scale=get_settings().simulator_time_scale,
            )
            self._devices[device_uid] = sim
        bus.local.attach_device(device_uid, sim.enqueue_command)
        sim.publish_status()
        log.info("SIMULATOR: attached simulated device %s", device_uid)
        return sim

    def detach(self, device_uid: str) -> None:
        with self._lock:
            self._devices.pop(device_uid, None)
        get_bus().local.detach_device(device_uid)

    def get(self, device_uid: str) -> Optional[SimulatedDevice]:
        with self._lock:
            return self._devices.get(device_uid)

    def attach_from_db(self, device: Device, db) -> SimulatedDevice:
        zone = db.get(Zone, device.zone_id) if device.zone_id else None
        field = db.get(Field, zone.field_id) if zone else None
        farm = db.get(Farm, field.farm_id) if field else None
        return self.attach(
            device.device_uid, farm_id=str(farm.id) if farm else None, zone_id=str(zone.id) if zone else None,
            area_m2=zone.area_m2 if zone else 50.0, soil_type=field.soil_type if field else "loam",
            flow_lpm=zone.flow_rate_lpm if zone else 8.0,
        )

    def load_all(self) -> int:
        with session_scope() as db:
            devices = list(db.scalars(select(Device).where(Device.is_simulated.is_(True))))
            for device in devices:
                self.attach_from_db(device, db)
        return len(devices)

    # ------------------------------------------------------------------ loop
    def tick_all(self) -> None:
        with self._lock:
            devices = list(self._devices.values())
        for sim in devices:
            try:
                sim.tick()
            except Exception:
                log.exception("SIMULATOR: tick failed for %s", sim.device_uid)

    def _run(self) -> None:
        interval = max(0.2, get_settings().simulator_interval_s)
        while not self._stop.wait(interval):
            self.tick_all()

    def start(self) -> None:
        if self._thread is not None:
            return
        count = self.load_all()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="device-simulator", daemon=True)
        self._thread.start()
        log.warning("SIMULATOR ENABLED (mock mode): %d simulated device(s) running. "
                    "Their data is stored and shown as SIMULATED.", count)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        with self._lock:
            uids = list(self._devices)
        for uid in uids:
            self.detach(uid)


_manager: Optional[SimulatorManager] = None


def get_simulator() -> SimulatorManager:
    global _manager
    if _manager is None:
        _manager = SimulatorManager()
    return _manager


def reset_simulator() -> None:
    global _manager
    if _manager is not None:
        _manager.stop()
    _manager = None
