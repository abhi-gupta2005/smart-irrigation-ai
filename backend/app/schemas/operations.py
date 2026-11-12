"""AI analysis, prediction, irrigation and notification schemas."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from .common import ORMModel
from .device import CommandOut


# ---------------------------------------------------------------------- AI image analysis
class AnalysisOut(ORMModel):
    id: uuid.UUID
    image_id: uuid.UUID
    farm_id: uuid.UUID
    field_id: uuid.UUID
    status: str
    overall_health: str
    image_quality: dict = {}
    crop_identification: dict = {}
    health_report: dict = {}
    model_versions: dict = {}
    error: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None
    image_width: Optional[int] = None
    image_height: Optional[int] = None
    captured_via: str = "upload"
    original_filename: str = ""


# ---------------------------------------------------------------------- predictions
class PredictionOut(ORMModel):
    id: uuid.UUID
    zone_id: uuid.UUID
    model_name: str
    model_version: str
    irrigation_required: bool
    water_mm: float
    water_litres: float
    duration_s: int
    interval_low_litres: Optional[float] = None
    interval_high_litres: Optional[float] = None
    confidence: str
    baseline_litres: Optional[float] = None
    window_start: Optional[datetime] = None
    window_end: Optional[datetime] = None
    explanation: list = []
    forecast: list = []
    data_quality: dict = {}
    features: dict = {}
    created_at: datetime


# ---------------------------------------------------------------------- irrigation
class StartRequest(BaseModel):
    duration_s: Optional[int] = Field(default=None, ge=5, le=7200)
    litres: Optional[float] = Field(default=None, gt=0, le=1e6)


class ModeRequest(BaseModel):
    mode: Literal["manual", "scheduled", "ai_auto"]


class SafetyCheckOut(BaseModel):
    name: str
    passed: bool
    detail: str
    blocking: bool


class DecisionOut(BaseModel):
    trigger: str
    action: str
    approved: bool
    duration_s: int
    litres: float
    litres_cap: float = 0.0
    summary: str
    reasons: List[str]
    checks: List[SafetyCheckOut]
    prediction_id: Optional[str] = None


class EventOut(ORMModel):
    id: uuid.UUID
    zone_id: uuid.UUID
    device_id: Optional[uuid.UUID] = None
    command_id: Optional[uuid.UUID] = None
    prediction_id: Optional[uuid.UUID] = None
    trigger: str
    status: str
    requested_at: datetime
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    planned_duration_s: Optional[int] = None
    planned_litres: Optional[float] = None
    actual_duration_s: Optional[int] = None
    actual_litres: Optional[float] = None
    stop_reason: Optional[str] = None
    decision: dict = {}
    is_simulated: bool


class StartResponse(BaseModel):
    decision: DecisionOut
    event: Optional[EventOut] = None
    command: Optional[CommandOut] = None


class AiCycleResponse(BaseModel):
    decision: Optional[DecisionOut] = None
    prediction: Optional[PredictionOut] = None
    event: Optional[EventOut] = None
    error: Optional[str] = None
    executed: bool


class ScheduleCreate(BaseModel):
    zone_id: uuid.UUID
    name: str = Field(default="Schedule", min_length=1, max_length=120)
    days_of_week: List[int] = Field(min_length=1, max_length=7, description="0 = Monday … 6 = Sunday")
    start_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="Local farm time HH:MM")
    duration_s: int = Field(ge=10, le=7200)
    enabled: bool = True

    @field_validator("days_of_week")
    @classmethod
    def _valid_days(cls, value: List[int]) -> List[int]:
        if any(d < 0 or d > 6 for d in value):
            raise ValueError("days_of_week values must be between 0 (Monday) and 6 (Sunday)")
        return sorted(set(value))


class ScheduleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    days_of_week: Optional[List[int]] = Field(default=None, min_length=1, max_length=7)
    start_time: Optional[str] = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    duration_s: Optional[int] = Field(default=None, ge=10, le=7200)
    enabled: Optional[bool] = None


class ScheduleOut(BaseModel):
    id: uuid.UUID
    zone_id: uuid.UUID
    name: str
    days_of_week: List[int]
    start_time: str
    duration_s: int
    enabled: bool
    last_run_at: Optional[datetime] = None


class ZoneStateOut(BaseModel):
    zone_id: uuid.UUID
    zone_name: str
    irrigation_mode: str
    device: Optional[dict] = None
    reading: Optional[dict] = None
    reading_age_s: Optional[float] = None
    active_event: Optional[EventOut] = None
    last_event: Optional[EventOut] = None
    litres_today: float
    max_daily_litres: float
    limits: dict
    latest_prediction: Optional[PredictionOut] = None
    is_simulated: bool


# ---------------------------------------------------------------------- notifications
class NotificationOut(ORMModel):
    id: uuid.UUID
    type: str
    severity: str
    title: str
    message: str
    data: dict = {}
    farm_id: Optional[uuid.UUID] = None
    zone_id: Optional[uuid.UUID] = None
    device_id: Optional[uuid.UUID] = None
    is_read: bool
    emailed_at: Optional[datetime] = None
    created_at: datetime


class UnreadCount(BaseModel):
    unread: int
