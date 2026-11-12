"""SQLAlchemy models. Importing this package registers every table on Base.metadata."""
from .base import Base, utcnow
from .device import Device, DeviceCommand, SensorReading
from .farm import Crop, CropRecord, Farm, Field, Zone
from .operations import (
    AIAnalysis, CropImage, IrrigationEvent, IrrigationSchedule, MLPrediction, Notification,
    WeatherRecord,
)
from .user import AuthToken, User, UserSession, UserSettings

__all__ = [
    "Base", "utcnow", "User", "UserSession", "AuthToken", "UserSettings", "Farm", "Field", "Zone",
    "Crop", "CropRecord", "Device", "SensorReading", "DeviceCommand", "WeatherRecord", "CropImage",
    "AIAnalysis", "MLPrediction", "IrrigationSchedule", "IrrigationEvent", "Notification",
]
