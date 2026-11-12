"""/api/v1/analytics – dashboard, trends, water accounting, exports."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import User
from app.security.deps import get_current_user
from app.services import analytics_service, report_service

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/dashboard", response_model=dict)
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Main dashboard: counts, live zone values, water use, weather, AI recommendations, crop health."""
    return analytics_service.dashboard(db, user)


@router.get("/summary", response_model=dict)
def summary(farm_id: Optional[uuid.UUID] = Query(None), zone_id: Optional[uuid.UUID] = Query(None),
            start: Optional[datetime] = Query(None), end: Optional[datetime] = Query(None),
            group_by: str = Query("day", pattern="^(day|week|month)$"),
            user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Sensor trends, water consumption, pump runtime, predicted vs actual, irrigation frequency,
    crop-health history and (when a baseline exists) estimated water savings."""
    start, end = analytics_service.default_range(start, end, days=7)
    return analytics_service.summary(db, user, farm_id, zone_id, start, end, group_by)


@router.get("/water-usage", response_model=dict)
def water_usage(farm_id: Optional[uuid.UUID] = Query(None), zone_id: Optional[uuid.UUID] = Query(None),
                start: Optional[datetime] = Query(None), end: Optional[datetime] = Query(None),
                group_by: str = Query("day", pattern="^(day|week|month)$"),
                user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    start, end = analytics_service.default_range(start, end, days=30)
    zones = analytics_service.resolve_zones(db, user, farm_id, zone_id)
    return analytics_service.water_usage(db, [z.id for z in zones], start, end, group_by,
                                         analytics_service.user_tz(user))


@router.get("/water-savings", response_model=list)
def water_savings(farm_id: Optional[uuid.UUID] = Query(None), zone_id: Optional[uuid.UUID] = Query(None),
                  start: Optional[datetime] = Query(None), end: Optional[datetime] = Query(None),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Savings vs. the conventional baseline. Zones without a valid baseline return available=false."""
    start, end = analytics_service.default_range(start, end, days=30)
    tz = analytics_service.user_tz(user)
    return [analytics_service.water_savings(db, z, start, end, tz)
            for z in analytics_service.resolve_zones(db, user, farm_id, zone_id)]


@router.get("/export/csv")
def export_csv(dataset: str = Query(..., description="sensor_readings | irrigation_events | predictions | water_usage"),
               farm_id: Optional[uuid.UUID] = Query(None), zone_id: Optional[uuid.UUID] = Query(None),
               start: Optional[datetime] = Query(None), end: Optional[datetime] = Query(None),
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    start, end = analytics_service.default_range(start, end, days=7)
    zones = analytics_service.resolve_zones(db, user, farm_id, zone_id)
    content = report_service.export_csv(db, user, dataset, zones, start, end)
    filename = f"{dataset}_{start:%Y%m%d}_{end:%Y%m%d}.csv"
    return Response(content=content, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/export/pdf")
def export_pdf(farm_id: Optional[uuid.UUID] = Query(None), zone_id: Optional[uuid.UUID] = Query(None),
               start: Optional[datetime] = Query(None), end: Optional[datetime] = Query(None),
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    start, end = analytics_service.default_range(start, end, days=7)
    content = report_service.build_pdf(db, user, farm_id, zone_id, start, end)
    filename = f"irrigation_report_{start:%Y%m%d}_{end:%Y%m%d}.pdf"
    return Response(content=content, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
