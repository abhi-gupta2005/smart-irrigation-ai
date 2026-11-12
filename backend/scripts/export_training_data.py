"""Export logged predictions + irrigation outcomes as training rows for retraining.

    python backend/scripts/export_training_data.py --out ai_engine/data/field_log.csv

LABELLING RULE (heuristic – review before use)
----------------------------------------------
There is no sensor for "water the crop needed", so the label is reconstructed from what happened:

* A prediction that led to a completed irrigation: the applied depth is scaled by how far the
  soil got towards the zone's target moisture,
      need_mm = applied_mm x (target - moisture_before) / (moisture_after - moisture_before)
  using the first reading 1-6 hours after the run. Rows are skipped when the soil response was
  smaller than 2 % (sensor not in the wetted zone) or the result is implausible (> 4 x applied).
* A prediction made while the soil was already at or above the target: need_mm = 0.

Only rows from real (non-simulated) devices are exported unless --include-simulated is given.
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402

from ai_engine.data_processing.features import RAW_FEATURES  # noqa: E402
from app.db.session import session_scope  # noqa: E402
from app.models import IrrigationEvent, MLPrediction, SensorReading, Zone  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "ai_engine" / "data" / "field_log.csv")
    parser.add_argument("--include-simulated", action="store_true")
    args = parser.parse_args()

    rows = []
    try:
        collect(rows, args.include_simulated)
    except DBAPIError as exc:
        raise SystemExit("Could not read the database (is DATABASE_URL set in backend/.env and has the "
                         f"backend been started once?): {exc.__class__.__name__}") from exc
    write(rows, args.out)


def collect(rows: list, include_simulated: bool) -> None:
    with session_scope() as db:
        for prediction in db.scalars(select(MLPrediction).order_by(MLPrediction.created_at)):
            features = prediction.features or {}
            zone = db.get(Zone, prediction.zone_id)
            moisture = features.get("soil_moisture_pct")
            if zone is None or moisture is None:
                continue
            if (prediction.data_quality or {}).get("uses_simulated_sensor_data") and not include_simulated:
                continue
            label = None
            event = db.scalar(select(IrrigationEvent).where(IrrigationEvent.prediction_id == prediction.id,
                                                            IrrigationEvent.status == "completed"))
            if event is not None and event.ended_at and event.actual_litres:
                after = db.scalar(
                    select(SensorReading).where(
                        SensorReading.zone_id == zone.id, SensorReading.soil_moisture_pct.is_not(None),
                        SensorReading.recorded_at >= event.ended_at + timedelta(hours=1),
                        SensorReading.recorded_at <= event.ended_at + timedelta(hours=6),
                    ).order_by(SensorReading.recorded_at))
                if after is not None and after.soil_moisture_pct - moisture >= 2.0:
                    applied_mm = event.actual_litres / zone.area_m2
                    need = applied_mm * (zone.moisture_target_pct - moisture) / (after.soil_moisture_pct - moisture)
                    if 0 <= need <= 4 * applied_mm:
                        label = round(need, 2)
            elif moisture >= zone.moisture_target_pct:
                label = 0.0
            if label is None:
                continue
            row = {name: features.get(name) for name in RAW_FEATURES}
            row.update(irrigation_need_mm=label, zone_id=str(zone.id), season_id=f"field-{zone.id}",
                       predicted_at=prediction.created_at.isoformat())
            rows.append(row)



def write(rows: list, out: Path) -> None:
    if not rows:
        print("No usable rows yet. Rows appear once AI-triggered irrigations have completed on real devices.")
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} labelled rows to {out}")


if __name__ == "__main__":
    main()
