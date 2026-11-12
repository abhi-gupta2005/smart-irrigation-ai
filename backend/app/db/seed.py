"""Idempotent seed data: the crop catalogue (FAO-56 parameters)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.data_processing.agronomy import CROPS
from app.models import Crop


def seed_crops(db: Session) -> int:
    existing = {name.lower() for name in db.scalars(select(Crop.name))}
    added = 0
    for params in CROPS.values():
        if params.name in existing:
            continue
        db.add(Crop(
            name=params.name, category=params.category, kc_ini=params.kc_ini, kc_mid=params.kc_mid,
            kc_end=params.kc_end, stage_days_initial=params.stage_days[0],
            stage_days_development=params.stage_days[1], stage_days_mid=params.stage_days[2],
            stage_days_late=params.stage_days[3], root_depth_max_m=params.root_depth_max_m,
            depletion_fraction=params.depletion_fraction,
        ))
        added += 1
    db.commit()
    return added
