"""Farm, field, zone and crop schemas."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from .common import ORMModel

SoilType = Literal["sand", "loamy_sand", "sandy_loam", "loam", "silt_loam", "clay_loam", "silty_clay", "clay"]
GrowthStage = Literal["initial", "development", "mid_season", "late_season"]
IrrigationMode = Literal["manual", "scheduled", "ai_auto"]


# ---------------------------------------------------------------------- crops
class CropOut(ORMModel):
    id: uuid.UUID
    name: str
    category: str
    kc_ini: float
    kc_mid: float
    kc_end: float
    stage_days_initial: int
    stage_days_development: int
    stage_days_mid: int
    stage_days_late: int
    root_depth_max_m: float
    depletion_fraction: float


class CropRecordCreate(BaseModel):
    field_id: uuid.UUID
    crop_id: uuid.UUID
    planting_date: date
    growth_stage: Optional[GrowthStage] = Field(
        default=None, description="Leave empty to derive the stage from the planting date.")
    expected_harvest_date: Optional[date] = None
    notes: str = Field(default="", max_length=2000)


class CropRecordUpdate(BaseModel):
    crop_id: Optional[uuid.UUID] = None
    planting_date: Optional[date] = None
    growth_stage: Optional[GrowthStage] = None
    clear_growth_stage: bool = False
    expected_harvest_date: Optional[date] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = Field(default=None, max_length=2000)


class CropRecordOut(ORMModel):
    id: uuid.UUID
    field_id: uuid.UUID
    crop_id: uuid.UUID
    crop_name: str
    crop_category: str
    planting_date: date
    growth_stage: Optional[str] = None
    current_growth_stage: str
    growth_stage_source: Literal["auto", "manual"]
    days_after_planting: int
    expected_harvest_date: Optional[date] = None
    is_active: bool
    notes: str


# ---------------------------------------------------------------------- zones
class ZoneBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    area_m2: float = Field(gt=0, le=1e7)
    crop_record_id: Optional[uuid.UUID] = None
    irrigation_mode: IrrigationMode = "manual"
    moisture_min_pct: Optional[float] = Field(default=None, ge=0, le=100)
    moisture_target_pct: Optional[float] = Field(default=None, ge=0, le=100)
    max_duration_s: int = Field(default=900, ge=10, le=7200)
    max_litres_per_event: float = Field(default=150.0, gt=0, le=1e6)
    max_daily_litres: float = Field(default=500.0, gt=0, le=1e7)
    min_tank_level_pct: float = Field(default=15.0, ge=0, le=100)
    min_interval_minutes: int = Field(default=60, ge=0, le=10080)
    rain_defer_probability_pct: float = Field(default=60.0, ge=0, le=100)
    rain_defer_mm: float = Field(default=3.0, ge=0, le=500)
    flow_rate_lpm: float = Field(default=8.0, gt=0, le=1000)
    application_efficiency: float = Field(default=0.85, gt=0, le=1)
    valve_index: int = Field(default=0, ge=0, le=3)
    baseline_daily_litres: Optional[float] = Field(default=None, ge=0, le=1e7)


class ZoneCreate(ZoneBase):
    field_id: uuid.UUID

    @model_validator(mode="after")
    def _check_thresholds(self):
        lo, hi = self.moisture_min_pct, self.moisture_target_pct
        if lo is not None and hi is not None and lo >= hi:
            raise ValueError("moisture_min_pct must be lower than moisture_target_pct")
        return self


class ZoneUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    area_m2: Optional[float] = Field(default=None, gt=0, le=1e7)
    crop_record_id: Optional[uuid.UUID] = None
    irrigation_mode: Optional[IrrigationMode] = None
    moisture_min_pct: Optional[float] = Field(default=None, ge=0, le=100)
    moisture_target_pct: Optional[float] = Field(default=None, ge=0, le=100)
    max_duration_s: Optional[int] = Field(default=None, ge=10, le=7200)
    max_litres_per_event: Optional[float] = Field(default=None, gt=0, le=1e6)
    max_daily_litres: Optional[float] = Field(default=None, gt=0, le=1e7)
    min_tank_level_pct: Optional[float] = Field(default=None, ge=0, le=100)
    min_interval_minutes: Optional[int] = Field(default=None, ge=0, le=10080)
    rain_defer_probability_pct: Optional[float] = Field(default=None, ge=0, le=100)
    rain_defer_mm: Optional[float] = Field(default=None, ge=0, le=500)
    flow_rate_lpm: Optional[float] = Field(default=None, gt=0, le=1000)
    application_efficiency: Optional[float] = Field(default=None, gt=0, le=1)
    valve_index: Optional[int] = Field(default=None, ge=0, le=3)
    baseline_daily_litres: Optional[float] = Field(default=None, ge=0, le=1e7)
    clear_baseline: bool = False


class ZoneOut(ORMModel):
    id: uuid.UUID
    field_id: uuid.UUID
    crop_record_id: Optional[uuid.UUID] = None
    name: str
    area_m2: float
    irrigation_mode: str
    moisture_min_pct: float
    moisture_target_pct: float
    max_duration_s: int
    max_litres_per_event: float
    max_daily_litres: float
    min_tank_level_pct: float
    min_interval_minutes: int
    rain_defer_probability_pct: float
    rain_defer_mm: float
    flow_rate_lpm: float
    application_efficiency: float
    valve_index: int
    baseline_daily_litres: Optional[float] = None
    created_at: datetime


class ThresholdSuggestion(BaseModel):
    soil_type: str
    crop: Optional[str] = None
    moisture_min_pct: float
    moisture_target_pct: float
    wilting_point_pct: float
    explanation: str


# ---------------------------------------------------------------------- fields
class FieldCreate(BaseModel):
    farm_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)
    area_m2: float = Field(gt=0, le=1e9)
    soil_type: SoilType = "loam"
    notes: str = Field(default="", max_length=2000)


class FieldUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    area_m2: Optional[float] = Field(default=None, gt=0, le=1e9)
    soil_type: Optional[SoilType] = None
    notes: Optional[str] = Field(default=None, max_length=2000)


class FieldOut(ORMModel):
    id: uuid.UUID
    farm_id: uuid.UUID
    name: str
    area_m2: float
    soil_type: str
    notes: str
    created_at: datetime


class FieldDetail(FieldOut):
    zones: List[ZoneOut] = []
    crop_records: List[CropRecordOut] = []


# ---------------------------------------------------------------------- farms
class FarmCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    location_name: str = Field(default="", max_length=200)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    area_ha: Optional[float] = Field(default=None, gt=0, le=1e6)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)

    @model_validator(mode="after")
    def _both_coordinates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Provide both latitude and longitude, or neither")
        return self


class FarmUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=2000)
    location_name: Optional[str] = Field(default=None, max_length=200)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    area_ha: Optional[float] = Field(default=None, gt=0, le=1e6)
    timezone: Optional[str] = Field(default=None, max_length=64)


class FarmOut(ORMModel):
    id: uuid.UUID
    name: str
    description: str
    location_name: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    elevation_m: Optional[float] = None
    area_ha: Optional[float] = None
    timezone: str
    created_at: datetime
    field_count: int = 0
    zone_count: int = 0
    device_count: int = 0


class FarmDetail(FarmOut):
    fields: List[FieldDetail] = []


# ---------------------------------------------------------------------- weather
class WeatherOut(BaseModel):
    available: bool
    farm_id: uuid.UUID
    stale: bool = False
    error: Optional[str] = None
    source: Optional[str] = None
    fetched_at: Optional[datetime] = None
    temperature_c: Optional[float] = None
    humidity_pct: Optional[float] = None
    wind_speed_ms: Optional[float] = None
    precipitation_mm: Optional[float] = None
    weather_code: Optional[int] = None
    description: Optional[str] = None
    rain_probability_24h_pct: Optional[float] = None
    rain_forecast_24h_mm: Optional[float] = None
    et0_today_mm: Optional[float] = None
    daily: List[dict] = []
    hourly: List[dict] = []
