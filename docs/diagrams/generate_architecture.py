"""Draws docs/diagrams/architecture.svg (system architecture overview).

    python docs/diagrams/generate_architecture.py
    rsvg-convert -z 1.5 architecture.svg -o architecture.png      # optional PNG copy
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
FONT = "font-family=\"'Segoe UI', Arial, Helvetica, sans-serif\""
INK, MUTED, LINE, PAPER = "#1b1d1f", "#5a5f66", "#c9cdd2", "#ffffff"
GREEN, BLUE, AMBER, GREY = "#1f7a4d", "#2a78d6", "#b7791f", "#6b7280"

parts: list[str] = []


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;")


def text(x, y, s, size=12.5, color=INK, weight="normal", anchor="start"):
    parts.append(f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{color}" font-weight="{weight}" '
                 f'text-anchor="{anchor}">{esc(s)}</text>')


def box(x, y, w, h, title, lines=(), fill="#f5f6f4", stroke=LINE, title_color=INK):
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}" stroke="{stroke}" '
                 f'stroke-width="1.5"/>')
    text(x + 14, y + 24, title, 14, title_color, "bold")
    for i, line in enumerate(lines):
        text(x + 14, y + 44 + i * 17, line, 11.5, MUTED)


def group(x, y, w, h, title, color):
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="none" stroke="{color}" '
                 f'stroke-width="1.6" stroke-dasharray="7 5"/>')
    text(x + 16, y - 8, title, 12, color, "bold")


def arrow(points, color=INK, label="", lx=None, ly=None, dash="", both=False, anchor="middle"):
    d = " ".join(f"{x},{y}" for x, y in points)
    extra = f' stroke-dasharray="{dash}"' if dash else ""
    start = f' marker-start="url(#arrow-{color[1:]}-start)"' if both else ""
    parts.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round"'
                 f'{extra} marker-end="url(#arrow-{color[1:]})"{start}/>')
    if label:
        text(lx, ly, label, 11.5, color, "bold", anchor)


def main() -> None:
    w, h = 1570, 900
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
                 f'role="img" aria-label="Smart Irrigation system architecture">')
    parts.append("<defs>")
    for color in (INK, GREEN, BLUE, AMBER, GREY):
        cid = color[1:]
        parts.append(f'<marker id="arrow-{cid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
                     f'markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>')
        parts.append(f'<marker id="arrow-{cid}-start" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="7" '
                     f'markerHeight="7" orient="auto"><path d="M10,0 L0,5 L10,10 z" fill="{color}"/></marker>')
    parts.append("</defs>")
    parts.append(f'<rect width="{w}" height="{h}" fill="{PAPER}"/>')
    text(40, 44, "Smart Irrigation with ML-Based Water Prediction – system architecture", 21, INK, "bold")
    text(40, 68, "Solid arrows: data that flows in real-hardware mode. Dashed: the built-in simulator used in "
                 "mock mode (everything it produces is labelled SIMULATED).", 12.5, MUTED)

    # ---- field ------------------------------------------------------------------------------
    group(30, 120, 300, 560, "FIELD – one controller per irrigation zone", GREEN)
    box(50, 140, 260, 118, "Sensors", ["capacitive soil moisture · DHT22", "BH1750 light · rain board",
                                       "YF-S201 flow · tank level"])
    box(50, 300, 260, 190, "ESP32 DevKit V1 firmware", [
        "calibration + median filtering", "safety task every 250 ms", "validates every pump command",
        "dry-run, tank, time, volume limits", "offline buffer + fail-safe rule", "emergency-stop latch (NVS)"],
        "#eef5f0", GREEN)
    box(50, 532, 260, 126, "Actuators", ["12 V pump + 2 solenoid valves", "logic-level MOSFET drivers",
                                         "flyback diodes, gate pull-downs", "separate fused 12 V rail"])
    arrow([(180, 258), (180, 300)], GREEN)
    arrow([(180, 490), (180, 532)], GREEN)

    # ---- broker -----------------------------------------------------------------------------
    box(440, 300, 220, 190, "MQTT broker", ["Mosquitto 2", "TLS on port 8883 only", "one login per device",
                                           "topic ACL: a device can only", "use its own topics"], "#eef3fb", BLUE)
    arrow([(310, 360), (440, 360)], BLUE, "telemetry · status", 386, 334)
    text(386, 350, "ack · alerts", 11.5, BLUE, "bold", "middle")
    arrow([(440, 440), (310, 440)], AMBER, "commands", 375, 460)

    # ---- backend ------------------------------------------------------------------------------
    group(730, 120, 520, 560, "SERVER – FastAPI backend (Python)", INK)
    box(750, 140, 230, 120, "Background workers", ["schedules · AI-assisted cycle", "offline detection",
                                                   "command expiry · weather refresh"])
    box(1000, 140, 230, 120, "REST API  /api/v1", ["auth · farms · fields · zones", "devices · sensors · irrigation",
                                                  "ai · predictions · analytics"])
    box(750, 310, 230, 170, "MQTT ingestion", ["validates every payload", "stores readings (invalid values",
                                               "become NULL, not errors)", "tracks acknowledgements",
                                               "raises alerts + notifications"])
    box(1000, 310, 230, 170, "Decision engine", ["manual · scheduled · AI-assisted", "safety checks always win",
                                                 "user limits clamp the amount", "rain deferral, daily cap",
                                                 "the ML only suggests"], "#fdf6e7", AMBER)
    box(750, 530, 480, 130, "AI engine", [
        "Water prediction: XGBoost / Random Forest / Gradient Boosting vs. FAO-56 ET baseline",
        "Crop-health screening: OpenCV colour + spot analysis (observations, not diagnoses)",
        "Crop identification: PyTorch pipeline – inactive until trained on labelled images"])
    arrow([(660, 395), (750, 395)], BLUE, both=True)
    arrow([(865, 260), (865, 285), (1060, 285), (1060, 310)], INK)
    arrow([(1150, 260), (1150, 310)], INK)
    arrow([(1115, 480), (1115, 530)], INK, "asks for a prediction", 1126, 510, anchor="start")
    arrow([(1000, 440), (990, 440), (990, 505), (700, 505), (700, 440), (660, 440)], AMBER,
          "validated command", 845, 500)

    # ---- web app -------------------------------------------------------------------------------
    box(1330, 140, 200, 190, "Next.js web app", ["dashboard + live sensors", "farm / device management",
                                                 "irrigation control", "camera crop analysis",
                                                 "analytics · CSV / PDF", "notifications · settings"],
        "#eef5f0", GREEN)
    arrow([(1330, 200), (1230, 200)], GREEN, both=True)
    text(1290, 188, "HTTPS", 11.5, GREEN, "bold", "middle")
    text(1290, 220, "JSON", 11.5, GREEN, "bold", "middle")

    # ---- data + external -------------------------------------------------------------------------
    box(750, 750, 230, 110, "PostgreSQL", ["19 tables · UUID keys · UTC", "migrations (Alembic)",
                                           "SQLite for the quick start"], "#eef3fb", BLUE)
    box(1000, 750, 230, 110, "Crop image storage", ["local folder, or", "Supabase Storage (optional)"])
    arrow([(865, 682), (865, 750)], BLUE, both=True)
    arrow([(1115, 682), (1115, 750)], INK, both=True)

    box(1330, 390, 200, 100, "Open-Meteo", ["current weather + 7-day", "forecast per farm location"])
    arrow([(1330, 440), (1254, 440)], GREY)
    text(1292, 430, "weather", 11.5, GREY, "bold", "middle")
    box(1330, 550, 200, 110, "Supabase (optional)", ["Auth: verification and", "recovery e-mails",
                                                    "Storage: crop photos"])
    arrow([(1330, 605), (1254, 605)], GREY, dash="6 5", both=True)

    box(440, 140, 220, 110, "Built-in device simulator", ["mock mode for demos + tests", "mirrors the firmware rules",
                                                         "data flagged \"sim\": true"], "#fffaf0", "#e2c98f")
    arrow([(660, 195), (705, 195), (705, 340), (750, 340)], GREY, dash="6 5", both=True)
    text(550, 270, "same payloads, in-process", 11.5, GREY, "bold", "middle")
    text(550, 286, "(no broker involved)", 11.5, GREY, "bold", "middle")

    parts.append("</svg>")
    (HERE / "architecture.svg").write_text("\n".join(parts) + "\n", encoding="utf-8")
    print("wrote architecture.svg")


if __name__ == "__main__":
    main()
