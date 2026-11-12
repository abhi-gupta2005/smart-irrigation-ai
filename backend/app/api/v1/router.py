"""Version 1 API router."""
from fastapi import APIRouter

from . import (
    ai, analytics, auth, crops, devices, farms, fields, irrigation, notifications, predictions, sensors,
    system, zones,
)

api_router = APIRouter()
for module in (auth, farms, fields, zones, devices, sensors, crops, ai, predictions, irrigation, analytics,
               notifications, system):
    api_router.include_router(module.router)
