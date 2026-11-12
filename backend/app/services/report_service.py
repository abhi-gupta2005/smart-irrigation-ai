"""CSV exports and the downloadable PDF report."""
from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime
from typing import Iterable, List, Optional, Sequence
from zoneinfo import ZoneInfo

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.models import Device, User, Zone
from app.repositories.device_repository import DeviceRepository, SensorRepository
from app.repositories.operations_repository import IrrigationRepository, PredictionRepository
from app.services import analytics_service
from app.services.errors import ServiceError

DATASETS = ("sensor_readings", "irrigation_events", "predictions", "water_usage")
GREEN = colors.HexColor("#1f7a4d")
INK = colors.HexColor("#0b0b0b")
MUTED = colors.HexColor("#52514e")
HAIRLINE = colors.HexColor("#e6e5e0")
SERIES = colors.HexColor("#2a78d6")


def _csv(header: Sequence[str], rows: Iterable[Sequence]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow(["" if v is None else v for v in row])
    return buffer.getvalue()


def _iso(value: Optional[datetime]) -> str:
    return value.isoformat() if value else ""


def export_csv(db: Session, user: User, dataset: str, zones: List[Zone], start: datetime,
               end: datetime) -> str:
    if dataset not in DATASETS:
        raise ServiceError(f"Unknown dataset '{dataset}'. Choose one of: {', '.join(DATASETS)}",
                           code="unknown_dataset")
    zone_ids = [z.id for z in zones]
    zone_names = {z.id: z.name for z in zones}
    if dataset == "sensor_readings":
        devices = DeviceRepository(db).list_for_owner(user.id, zone_ids=zone_ids)
        names = {d.id: d.device_uid for d in devices}
        rows = SensorRepository(db).history(device_ids=[d.id for d in devices], start=start, end=end,
                                            limit=200_000)
        return _csv(
            ["recorded_at_utc", "device", "zone", "soil_moisture_pct", "temperature_c", "humidity_pct",
             "light_lux", "rain_detected", "flow_lpm", "total_litres", "tank_level_pct", "pump_on",
             "is_buffered", "is_simulated"],
            ([_iso(r.recorded_at), names.get(r.device_id, ""), zone_names.get(r.zone_id, ""),
              r.soil_moisture_pct, r.temperature_c, r.humidity_pct, r.light_lux, r.rain_detected,
              r.flow_lpm, r.total_litres, r.tank_level_pct, r.pump_on, r.is_buffered, r.is_simulated]
             for r in rows),
        )
    if dataset == "irrigation_events":
        events = IrrigationRepository(db).events(zone_ids, start=start, end=end, limit=100_000)
        return _csv(
            ["requested_at_utc", "zone", "trigger", "status", "started_at_utc", "ended_at_utc",
             "planned_duration_s", "planned_litres", "actual_duration_s", "actual_litres", "stop_reason",
             "is_simulated"],
            ([_iso(e.requested_at), zone_names.get(e.zone_id, ""), e.trigger, e.status, _iso(e.started_at),
              _iso(e.ended_at), e.planned_duration_s, e.planned_litres, e.actual_duration_s,
              e.actual_litres, e.stop_reason, e.is_simulated] for e in reversed(events)),
        )
    if dataset == "predictions":
        rows = [p for z in zone_ids for p in PredictionRepository(db).list_for_owner(user.id, z, limit=5000)
                if start <= p.created_at <= end]
        rows.sort(key=lambda p: p.created_at)
        return _csv(
            ["created_at_utc", "zone", "model", "version", "irrigation_required", "water_mm", "water_litres",
             "interval_low_litres", "interval_high_litres", "confidence", "baseline_litres",
             "soil_moisture_pct", "temperature_c", "humidity_pct", "forecast_rain_24h_mm"],
            ([_iso(p.created_at), zone_names.get(p.zone_id, ""), p.model_name, p.model_version,
              p.irrigation_required, p.water_mm, p.water_litres, p.interval_low_litres,
              p.interval_high_litres, p.confidence, p.baseline_litres,
              (p.features or {}).get("soil_moisture_pct"), (p.features or {}).get("temperature_c"),
              (p.features or {}).get("humidity_pct"), (p.features or {}).get("forecast_rain_24h_mm")]
             for p in rows),
        )
    usage = analytics_service.water_usage(db, zone_ids, start, end, "day", analytics_service.user_tz(user))
    return _csv(["date", "litres", "irrigation_events", "pump_runtime_s", "approved_litres"],
                ([b["period"], b["litres"], b["events"], b["runtime_s"], b["predicted_litres"]]
                 for b in usage["periods"]))


def _table(data: List[List], widths: Optional[List[float]] = None) -> Table:
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("TEXTCOLOR", (0, 0), (-1, 0), INK),
        ("TEXTCOLOR", (0, 1), (-1, -1), INK),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, GREEN),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, HAIRLINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]))
    return table


def _usage_chart(periods: List[dict]) -> Optional[Drawing]:
    periods = periods[-31:]
    if not periods or not any(p["litres"] for p in periods):
        return None
    drawing = Drawing(170 * mm, 55 * mm)
    chart = VerticalBarChart()
    chart.x, chart.y, chart.width, chart.height = 12 * mm, 9 * mm, 152 * mm, 40 * mm
    chart.data = [[p["litres"] for p in periods]]
    chart.bars[0].fillColor = SERIES
    chart.bars[0].strokeColor = None
    chart.barWidth = 4
    chart.valueAxis.valueMin = 0
    chart.valueAxis.strokeColor = HAIRLINE
    chart.valueAxis.gridStrokeColor = HAIRLINE
    chart.valueAxis.visibleGrid = True
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.labels.fillColor = MUTED
    chart.categoryAxis.strokeColor = HAIRLINE
    step = max(1, len(periods) // 8)
    chart.categoryAxis.categoryNames = [p["period"][5:] if i % step == 0 else "" for i, p in enumerate(periods)]
    chart.categoryAxis.labels.fontSize = 7
    chart.categoryAxis.labels.fillColor = MUTED
    drawing.add(chart)
    return drawing


def build_pdf(db: Session, user: User, farm_id: Optional[uuid.UUID], zone_id: Optional[uuid.UUID],
              start: datetime, end: datetime) -> bytes:
    data = analytics_service.summary(db, user, farm_id, zone_id, start, end, "day")
    tz = ZoneInfo(data["range"]["timezone"])
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Title"], textColor=GREEN, fontSize=18, alignment=0, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], textColor=INK, fontSize=12, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9, textColor=INK, leading=12.5)
    note = ParagraphStyle("note", parent=body, textColor=MUTED, fontSize=8)

    def fmt(ts: datetime) -> str:
        return ts.astimezone(tz).strftime("%d %b %Y %H:%M")

    usage = data["water_usage"]
    story: List = [
        Paragraph("Smart Irrigation – Water &amp; Irrigation Report", h1),
        Paragraph(f"{fmt(start)} – {fmt(end)} ({data['range']['timezone']}) · account {user.email}", note),
        Paragraph("Zones: " + (", ".join(z["name"] for z in data["zones"]) or "none"), note),
    ]
    simulated = usage["contains_simulated_data"] or data["sensor_trends"]["contains_simulated_data"]
    if simulated:
        story.append(Spacer(1, 4))
        story.append(Paragraph("<b>This report contains SIMULATED device data</b> (built-in device "
                               "simulator). Figures do not describe a real field.", body))

    story.append(Paragraph("Summary", h2))
    story.append(_table([
        ["Metric", "Value"],
        ["Total water applied", f"{usage['total_litres']:.1f} L"],
        ["Irrigation events", str(usage["total_events"])],
        ["Irrigation frequency", f"{data['irrigation_frequency']['events_per_week']:.1f} events / week"],
        ["Pump runtime", f"{usage['total_runtime_s'] / 60.0:.1f} min"],
        ["Water by trigger", ", ".join(f"{k.replace('_', ' ')}: {v:.0f} L" for k, v in usage["by_trigger"].items()) or "–"],
    ], [60 * mm, 110 * mm]))

    story.append(Paragraph("Daily water consumption (litres)", h2))
    chart = _usage_chart(usage["periods"])
    story.append(chart if chart else Paragraph("No irrigation was recorded in this period.", body))
    active_days = [p for p in usage["periods"] if p["events"]]
    if active_days:
        story.append(_table(
            [["Date", "Litres", "Events", "Pump runtime (min)", "Approved (L)"]]
            + [[p["period"], f"{p['litres']:.1f}", p["events"], f"{p['runtime_s'] / 60.0:.1f}",
                f"{p['predicted_litres']:.1f}"] for p in active_days[-40:]],
            [34 * mm] * 5))

    story.append(Paragraph("Sensor averages", h2))
    points = data["sensor_trends"]["points"]

    def mean(field: str) -> str:
        values = [p[field] for p in points if p.get(field) is not None]
        return f"{sum(values) / len(values):.1f}" if values else "–"

    story.append(_table([
        ["Soil moisture (%)", "Temperature (°C)", "Humidity (%)", "Tank level (%)", "Samples"],
        [mean("soil_moisture_pct"), mean("temperature_c"), mean("humidity_pct"), mean("tank_level_pct"),
         str(data["sensor_trends"]["rows"])],
    ], [34 * mm] * 5))

    story.append(Paragraph("Predicted vs. actual water use (AI-triggered events)", h2))
    pva = data["predicted_vs_actual"]
    if pva["events"]:
        story.append(_table(
            [["Time", "ML requirement (L)", "Approved (L)", "Delivered (L)", "Result"]]
            + [[fmt(e["at"]), f"{e['predicted_litres']:.1f}", f"{e['approved_litres'] or 0:.1f}",
                f"{e['actual_litres'] or 0:.1f}", e["stop_reason"] or e["status"]] for e in pva["events"][-30:]],
            [38 * mm, 34 * mm, 30 * mm, 30 * mm, 38 * mm]))
        story.append(Paragraph(pva["definition"], note))
    else:
        story.append(Paragraph(pva["note"] or "No data.", body))

    story.append(Paragraph("Estimated water savings", h2))
    name_by_id = {z["id"]: z["name"] for z in data["zones"]}
    for item in data["water_savings"]:
        label = name_by_id.get(item["zone_id"], "Zone")
        if item["available"]:
            story.append(Paragraph(
                f"<b>{label}:</b> {item['saved_litres']:.0f} L saved ({item['saved_pct']:.1f} %) – "
                f"{item['actual_litres']:.0f} L used vs. a baseline of {item['baseline_litres']:.0f} L over "
                f"{item['days']} days. Baseline: {item['baseline_definition']}", body))
        else:
            story.append(Paragraph(f"<b>{label}:</b> not calculated – {item['reason']}", body))

    story.append(Spacer(1, 10))
    story.append(Paragraph(f"Generated {fmt(datetime.now(tz))} by the Smart Irrigation platform. All "
                           "values are taken from stored sensor readings and irrigation events.", note))
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                      bottomMargin=16 * mm, title="Smart Irrigation Report", author="Smart Irrigation").build(story)
    return buffer.getvalue()
