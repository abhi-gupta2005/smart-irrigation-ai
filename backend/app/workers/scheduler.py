"""Background workers (one lightweight scheduler thread, no external queue required).

Jobs
----
* device_offline   – mark devices offline after DEVICE_OFFLINE_AFTER_S without a message
* command_expiry   – expire unacknowledged commands, close runs that never reported back
* schedules        – start due scheduled irrigations
* ai_auto          – AI-assisted cycle for zones in ai_auto mode
* weather_refresh  – keep the forecast cache warm for farms with coordinates

Each job runs in its own database transaction; a failing job is logged and retried on its
next interval without affecting the others.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable, List, Optional

from sqlalchemy import select

from app.config.settings import get_settings
from app.db.session import session_scope
from app.models import Farm
from app.services import ingestion_service, irrigation_service, weather_service

log = logging.getLogger(__name__)


@dataclass
class Job:
    name: str
    interval_s: float
    func: Callable[[], None]
    next_run: float = 0.0
    runs: int = 0
    failures: int = 0
    last_error: Optional[str] = None


def _device_offline() -> None:
    with session_scope() as db:
        ingestion_service.detect_offline_devices(db)


def _command_expiry() -> None:
    with session_scope() as db:
        ingestion_service.expire_commands(db)


def _schedules() -> None:
    with session_scope() as db:
        irrigation_service.run_due_schedules(db)


def _ai_auto() -> None:
    with session_scope() as db:
        irrigation_service.run_all_ai_zones(db)


def _weather_refresh() -> None:
    with session_scope() as db:
        for farm in db.scalars(select(Farm).where(Farm.latitude.is_not(None), Farm.longitude.is_not(None))):
            weather_service.get_weather(db, farm)
            db.commit()


class WorkerScheduler:
    def __init__(self) -> None:
        settings = get_settings()
        self.jobs: List[Job] = [
            Job("device_offline", 20.0, _device_offline),
            Job("command_expiry", 10.0, _command_expiry),
            Job("schedules", float(settings.schedule_check_interval_s), _schedules),
            Job("ai_auto", float(settings.ai_auto_interval_s), _ai_auto),
            Job("weather_refresh", float(settings.weather_cache_minutes * 60), _weather_refresh),
        ]
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def run_pending(self, now: Optional[float] = None) -> None:
        now = time.monotonic() if now is None else now
        for job in self.jobs:
            if now < job.next_run:
                continue
            job.next_run = now + job.interval_s
            job.runs += 1
            try:
                job.func()
                job.last_error = None
            except Exception as exc:
                job.failures += 1
                job.last_error = f"{exc.__class__.__name__}: {exc}"
                log.exception("Worker job '%s' failed", job.name)

    def _loop(self) -> None:
        start = time.monotonic()
        for index, job in enumerate(self.jobs):  # stagger first runs; give devices time to connect
            job.next_run = start + 15.0 + index * 2.0
        while not self._stop.wait(1.0):
            self.run_pending()

    def start(self) -> None:
        if self._thread is None:
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="workers", daemon=True)
            self._thread.start()
            log.info("Background workers started: %s", ", ".join(j.name for j in self.jobs))

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
            self._thread = None


_scheduler: Optional[WorkerScheduler] = None


def get_scheduler() -> WorkerScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = WorkerScheduler()
    return _scheduler
