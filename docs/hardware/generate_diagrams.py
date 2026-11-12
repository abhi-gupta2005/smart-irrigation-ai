"""Generates the hardware diagrams (SVG) from the pin mapping in firmware/include/config.h.

    python docs/hardware/generate_diagrams.py

Outputs (same folder): wiring_diagram.svg, driver_stage.svg, power_distribution.svg
PNG copies for reports:  rsvg-convert -z 2 wiring_diagram.svg -o wiring_diagram.png   (or open
the SVG in a browser / Inkscape and export).
"""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE.parents[1] / "firmware" / "include" / "config.h"

FONT = "font-family=\"'Segoe UI', Arial, Helvetica, sans-serif\""
INK, MUTED, LINE, PAPER, PANEL = "#1b1d1f", "#5a5f66", "#c9cdd2", "#ffffff", "#f5f6f4"
C_SIGNAL, C_12V, C_5V, C_3V3, C_GND, C_CTRL = "#2a78d6", "#c0392b", "#d9822b", "#b0338a", "#1b1d1f", "#1f7a4d"


def pins() -> dict[str, int]:
    """Read the PIN_* numbers from config.h so the diagram can never disagree with the firmware."""
    text = CONFIG.read_text(encoding="utf-8")
    return {name: int(value) for name, value in re.findall(r"#define\s+(PIN_\w+)\s+(\d+)", text)}


class Svg:
    def __init__(self, width: int, height: int, title: str):
        self.w, self.h, self.parts = width, height, []
        self.parts.append(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
            f'height="{height}" role="img" aria-label="{title}">')
        self.parts.append(f'<rect width="{width}" height="{height}" fill="{PAPER}"/>')

    def text(self, x, y, s, size=13, color=INK, weight="normal", anchor="start", style=""):
        s = str(s).replace("&", "&amp;").replace("<", "&lt;")
        self.parts.append(f'<text x="{x}" y="{y}" {FONT} font-size="{size}" fill="{color}" '
                          f'font-weight="{weight}" text-anchor="{anchor}" {style}>{s}</text>')

    def rect(self, x, y, w, h, fill=PANEL, stroke=LINE, r=8, sw=1.4):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" '
                          f'stroke="{stroke}" stroke-width="{sw}"/>')

    def line(self, points, color=C_SIGNAL, sw=2.2, dash=""):
        d = " ".join(f"{x},{y}" for x, y in points)
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{sw}" '
                          f'stroke-linejoin="round" stroke-linecap="round"{extra}/>')

    def dot(self, x, y, color=C_SIGNAL, r=4):
        self.parts.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>')

    def tag(self, x, y, label, color):
        """Net label: a supply / ground connection that is not drawn as a wire."""
        w = 12 + 7.2 * len(label)
        self.parts.append(f'<rect x="{x}" y="{y - 11}" width="{w}" height="18" rx="9" fill="{color}"/>')
        self.text(x + w / 2, y + 2.5, label, 11, "#ffffff", "bold", "middle")
        return w

    def block(self, x, y, w, h, title, subtitle="", fill=PANEL):
        self.rect(x, y, w, h, fill)
        self.text(x + 12, y + 22, title, 14, INK, "bold")
        if subtitle:
            self.text(x + 12, y + 39, subtitle, 11.5, MUTED)

    def resistor(self, x, y, label, vertical=False, color=C_SIGNAL):
        """IEC resistor symbol centred on (x, y); returns nothing, wires are drawn by the caller."""
        if vertical:
            self.parts.append(f'<rect x="{x - 7}" y="{y - 18}" width="14" height="36" fill="{PAPER}" '
                              f'stroke="{color}" stroke-width="2"/>')
            self.text(x + 13, y + 4, label, 11.5, INK)
        else:
            self.parts.append(f'<rect x="{x - 18}" y="{y - 7}" width="36" height="14" fill="{PAPER}" '
                              f'stroke="{color}" stroke-width="2"/>')
            self.text(x, y - 12, label, 11.5, INK, anchor="middle")

    def ground(self, x, y, color=C_GND):
        self.line([(x, y), (x, y + 8)], color, 2)
        for i, half in enumerate((11, 7, 3)):
            self.line([(x - half, y + 8 + i * 4), (x + half, y + 8 + i * 4)], color, 2)

    def diode(self, x, y, label, color=INK):
        """Vertical diode centred on (x, y) with the cathode (bar) at the top."""
        self.parts.append(f'<polygon points="{x - 9},{y + 8} {x + 9},{y + 8} {x},{y - 8}" fill="{PAPER}" '
                          f'stroke="{color}" stroke-width="2" stroke-linejoin="round"/>')
        self.line([(x - 9, y - 8), (x + 9, y - 8)], color, 2.4)
        self.text(x + 15, y + 4, label, 11.5, INK)

    def mosfet(self, x, y, label):
        """Simplified N-channel MOSFET: gate at (x-30, y), drain at (x, y-26), source at (x, y+26)."""
        self.line([(x - 30, y), (x - 12, y)], C_CTRL, 2.2)             # gate lead
        self.line([(x - 12, y - 16), (x - 12, y + 16)], INK, 2.4)       # gate plate
        self.line([(x - 6, y - 20), (x - 6, y + 20)], INK, 3.2)         # channel
        self.line([(x - 6, y - 14), (x, y - 14), (x, y - 26)], INK, 2.2)  # drain
        self.line([(x - 6, y + 14), (x, y + 14), (x, y + 26)], INK, 2.2)  # source
        self.line([(x - 6, y), (x, y), (x, y + 14)], INK, 1.6)          # body connection
        self.parts.append(f'<polygon points="{x - 5},{y} {x + 1},{y - 4} {x + 1},{y + 4}" fill="{INK}"/>')
        self.text(x + 12, y - 2, label, 11.5, INK, "bold")
        self.text(x - 26, y - 8, "G", 10, MUTED)
        self.text(x + 5, y - 20, "D", 10, MUTED)
        self.text(x + 5, y + 26, "S", 10, MUTED)

    def save(self, name: str) -> None:
        (HERE / name).write_text("\n".join(self.parts) + "\n</svg>\n", encoding="utf-8")
        print("wrote", name)


# ============================================================================== wiring diagram
def wiring_diagram(p: dict[str, int]) -> None:
    s = Svg(1640, 1260, "Smart Irrigation controller wiring diagram")
    s.text(40, 44, "Smart Irrigation controller – wiring diagram", 22, INK, "bold")
    s.text(40, 68, "ESP32 DevKit V1 (30-pin). GPIO numbers are read from firmware/include/config.h. "
                   "Coloured tags are net labels: join every tag of the same name.", 13, MUTED)

    # ---- power chain (top) ------------------------------------------------------------
    s.block(40, 92, 230, 66, "12 V DC supply", "≥ 5 A, regulated adapter / SMPS")
    s.block(330, 92, 150, 66, "Fuse F1", "5 A, blade or glass")
    s.block(560, 92, 250, 66, "Buck converter", "LM2596 module, set to 5.0 V, ≥ 2 A")
    s.block(900, 92, 230, 66, "C1 1000 µF / 25 V", "bulk capacitor at the drivers")
    s.line([(270, 125), (330, 125)], C_12V, 3)
    s.line([(480, 125), (560, 125)], C_12V, 3)
    s.line([(520, 125), (520, 178), (1210, 178)], C_12V, 3)
    s.dot(520, 125, C_12V)
    s.line([(1015, 178), (1015, 158)], C_12V, 3)
    s.dot(1015, 178, C_12V)
    s.tag(1216, 178, "12 V", C_12V)
    s.text(1275, 182, "to pump and valves (+)", 12, MUTED)
    s.line([(810, 125), (850, 125)], C_5V, 3)
    s.tag(856, 125, "5 V", C_5V)
    s.text(1160, 118, "The ESP32 on-board regulator makes 3.3 V", 12, MUTED)
    s.text(1160, 135, "from the 5 V on VIN  →", 12, MUTED)
    s.tag(1305, 131, "3V3", C_3V3)
    s.tag(40, 208, "GND", C_GND)
    s.text(92, 212, "Star ground: supply negative, buck converter GND, ESP32 GND and all MOSFET sources "
                    "meet at ONE point.", 12, MUTED)

    # ---- ESP32 -------------------------------------------------------------------------
    ex, ey, ew, eh = 640, 232, 360, 950
    s.rect(ex, ey, ew, eh, "#eef5f0", C_CTRL, 12, 2)
    s.text(ex + ew / 2, ey + 30, "ESP32 DevKit V1", 18, INK, "bold", "middle")
    s.text(ex + ew / 2, ey + 48, "ESP-WROOM-32 · 3.3 V logic", 12, MUTED, anchor="middle")
    s.text(ex + 96, 1010, "Power:  VIN", 12.5, INK, "bold")
    s.tag(ex + 172, 1006, "5 V", C_5V)
    s.text(ex + 220, 1010, "GND", 12.5, INK, "bold")
    s.tag(ex + 254, 1006, "GND", C_GND)
    s.text(ex + ew / 2, ey + eh - 14, "USB: programming + serial calibration console", 11.5, MUTED, anchor="middle")

    def left_pin(y, name, note=""):
        s.dot(ex, y, C_SIGNAL)
        s.text(ex + 12, y + 4.5, f"GPIO{p[name]}", 13, INK, "bold")
        if note:
            s.text(ex + 78, y + 4.5, note, 11, MUTED)

    def right_pin(y, name, note=""):
        s.dot(ex + ew, y, C_CTRL)
        s.text(ex + ew - 12, y + 4.5, f"GPIO{p[name]}", 13, INK, "bold", "end")
        if note:
            s.text(ex + ew - 78, y + 4.5, note, 11, MUTED, anchor="end")

    bx, bw = 40, 330           # sensor blocks
    wire_x0 = bx + bw

    # 1 soil
    y = 276
    s.block(bx, y, bw, 78, "Capacitive soil moisture probe", "v1.2 / v2.0, analog output 0–3 V")
    s.tag(bx + 12, y + 62, "3V3", C_3V3); s.tag(bx + 60, y + 62, "GND", C_GND)
    s.text(wire_x0 - 10, y + 44, "AOUT", 11.5, INK, anchor="end")
    s.line([(wire_x0, y + 40), (ex, y + 40)])
    left_pin(y + 40, "PIN_SOIL_MOISTURE", "ADC1_CH6, input only")

    # 2 rain
    y = 372
    s.block(bx, y, bw, 96, "Rain sensor board", "FC-37 / YL-83 plate + comparator module")
    s.tag(bx + 12, y + 80, "GND", C_GND)
    s.text(wire_x0 - 10, y + 44, "AO", 11.5, INK, anchor="end")
    s.line([(wire_x0, y + 40), (ex, y + 40)])
    left_pin(y + 40, "PIN_RAIN_ANALOG", "ADC1_CH7, input only")
    s.text(wire_x0 - 10, y + 76, "VCC", 11.5, INK, anchor="end")
    s.line([(wire_x0, y + 72), (ex, y + 72)], C_3V3)
    left_pin(y + 72, "PIN_RAIN_POWER", "supplies the board while sampling")

    # 3 DHT22
    y = 520
    s.block(bx, y, bw, 78, "DHT22 (AM2302)", "air temperature + relative humidity")
    s.tag(bx + 12, y + 62, "3V3", C_3V3); s.tag(bx + 60, y + 62, "GND", C_GND)
    s.text(wire_x0 - 10, y + 44, "DATA", 11.5, INK, anchor="end")
    s.line([(wire_x0, y + 40), (ex, y + 40)])
    s.dot(470, y + 40)
    s.line([(470, y + 40), (470, y + 20)])
    s.resistor(470, y + 2, "10 kΩ pull-up", vertical=True)
    s.line([(470, y - 16), (470, y - 24)], C_3V3)
    s.tag(452, y - 31, "3V3", C_3V3)
    left_pin(y + 40, "PIN_DHT", "single-wire data")

    # 4 BH1750
    y = 626
    s.block(bx, y, bw, 96, "BH1750 light sensor (GY-302)", "I²C address 0x23, ADDR pin to GND")
    s.tag(bx + 12, y + 80, "3V3", C_3V3); s.tag(bx + 60, y + 80, "GND", C_GND)
    s.text(wire_x0 - 10, y + 44, "SDA", 11.5, INK, anchor="end")
    s.line([(wire_x0, y + 40), (ex, y + 40)])
    left_pin(y + 40, "PIN_I2C_SDA", "I²C data")
    s.text(wire_x0 - 10, y + 76, "SCL", 11.5, INK, anchor="end")
    s.line([(wire_x0, y + 72), (ex, y + 72)])
    left_pin(y + 72, "PIN_I2C_SCL", "I²C clock")

    # 5 flow
    y = 748
    s.block(bx, y, bw, 96, "YF-S201 water flow sensor", "hall sensor, ≈ 450 pulses per litre")
    s.tag(bx + 12, y + 80, "5 V", C_5V); s.tag(bx + 56, y + 80, "GND", C_GND)
    s.text(wire_x0 - 10, y + 44, "PULSE", 11.5, INK, anchor="end")
    s.line([(wire_x0, y + 40), (ex, y + 40)])
    s.resistor(440, y + 40, "10 kΩ")
    s.dot(540, y + 40)
    s.line([(540, y + 40), (540, y + 54)])
    s.resistor(540, y + 72, "20 kΩ", vertical=True)
    s.ground(540, y + 90)
    s.text(518, y + 110, "5 V → 3.3 V divider", 11, MUTED, anchor="end")
    left_pin(y + 40, "PIN_FLOW_SENSOR", "interrupt, pulse count")

    # 6 ultrasonic
    y = 884
    s.block(bx, y, bw, 112, "Ultrasonic tank level sensor", "JSN-SR04T (waterproof) or HC-SR04")
    s.tag(bx + 12, y + 96, "5 V", C_5V); s.tag(bx + 56, y + 96, "GND", C_GND)
    s.text(wire_x0 - 10, y + 44, "TRIG", 11.5, INK, anchor="end")
    s.line([(wire_x0, y + 40), (ex, y + 40)], C_CTRL)
    left_pin(y + 40, "PIN_TANK_TRIG", "10 µs trigger pulse (output)")
    s.text(wire_x0 - 10, y + 76, "ECHO", 11.5, INK, anchor="end")
    s.line([(wire_x0, y + 72), (ex, y + 72)])
    s.resistor(440, y + 72, "1 kΩ")
    s.dot(540, y + 72)
    s.line([(540, y + 72), (540, y + 86)])
    s.resistor(540, y + 104, "2 kΩ", vertical=True)
    s.ground(540, y + 122)
    s.text(518, y + 140, "5 V → 3.3 V divider", 11, MUTED, anchor="end")
    left_pin(y + 72, "PIN_TANK_ECHO", "echo time → distance")

    # 7 float switch + 8 e-stop
    y = 1040
    s.block(bx, y, bw, 58, "Float switch (optional)", "closes to GND when the tank is empty")
    s.tag(bx + 262, y + 28, "GND", C_GND)
    s.line([(wire_x0, y + 29), (ex, y + 29)])
    left_pin(y + 29, "PIN_TANK_FLOAT", "internal pull-up")
    y = 1112
    s.block(bx, y, bw, 58, "Emergency-stop push button", "normally open, closes to GND", "#fdf1ef")
    s.tag(bx + 262, y + 28, "GND", C_GND)
    s.line([(wire_x0, y + 29), (ex, y + 29)])
    left_pin(y + 29, "PIN_ESTOP_BUTTON", "internal pull-up; stop is latched")

    # ---- actuators (right) ----------------------------------------------------------------
    ax, aw = 1270, 330

    def driver(y, pin, q, load, load_note, diode):
        right_pin(y + 60, pin, "active HIGH")
        s.line([(ex + ew, y + 60), (1090, y + 60)], C_CTRL)
        s.resistor(1050, y + 60, "220 Ω", color=C_CTRL)
        s.dot(1090, y + 60, C_CTRL)
        s.line([(1090, y + 60), (1090, y + 74)], C_CTRL)
        s.resistor(1090, y + 92, "10 kΩ", vertical=True, color=C_CTRL)
        s.ground(1090, y + 110)
        s.line([(1090, y + 60), (1120, y + 60)], C_CTRL)
        s.mosfet(1150, y + 60, q)
        s.ground(1150, y + 86)
        s.line([(1150, y + 34), (1150, y + 22), (ax, y + 22)], INK, 2.2)
        s.block(ax, y - 6, aw, 150, load, load_note)
        s.text(ax + 12, y + 58, "–  terminal  →  MOSFET drain", 11.5, INK)
        s.tag(ax + 12, y + 80, "12 V", C_12V)
        s.text(ax + 62, y + 84, "+  terminal", 11.5, INK)
        s.text(ax + 12, y + 110, f"Flyback diode {diode} across the terminals,", 11, MUTED)
        s.text(ax + 12, y + 126, "cathode (stripe) to + 12 V.", 11, MUTED)

    driver(262, "PIN_PUMP", "Q1", "12 V DC water pump", "diaphragm / submersible, ≤ 3 A", "1N5822")
    driver(446, "PIN_VALVE_1", "Q2", "Solenoid valve 1 (12 V)", "normally closed, zone line 1", "1N4007")
    driver(630, "PIN_VALVE_2", "Q3", "Solenoid valve 2 (12 V)", "normally closed, zone line 2 (optional)", "1N4007")

    right_pin(840, "PIN_STATUS_LED", "on-board LED")
    s.text(ex + ew + 16, 844.5, "status: connecting / online / pump running / fault", 11.5, MUTED)

    # ---- notes ---------------------------------------------------------------------------------
    nx, ny = 1040, 900
    s.rect(nx, ny, 560, 250, "#fffaf0", "#e2c98f")
    s.text(nx + 16, ny + 26, "Safety notes", 14, INK, "bold")
    notes = [
        "Q1–Q3: logic-level N-MOSFET that switches fully at 3.3 V gate",
        "voltage (IRLZ44N, IRLB8721). An IRFZ44N / IRF540 is NOT suitable.",
        "The 10 kΩ gate pull-downs keep pump and valves OFF while the",
        "ESP32 boots, resets or is being flashed.",
        "Flyback diodes are mandatory on every inductive load.",
        "Never feed a 5 V signal directly into a GPIO: use the dividers.",
        "Analog sensors use ADC1 pins only (ADC2 is unusable with Wi-Fi).",
        "Keep the 12 V wiring (≥ 0.75 mm²) away from the sensor leads.",
        "Mains-powered pumps need a certified contactor / relay enclosure",
        "installed by a qualified person – not covered by this design.",
    ]
    for i, line in enumerate(notes):
        s.text(nx + 16, ny + 50 + i * 19.5, line, 12, INK)

    # ---- legend ---------------------------------------------------------------------------------
    lx, ly = 40, 1222
    items = [("sensor signal", C_SIGNAL), ("control output", C_CTRL), ("12 V power", C_12V),
             ("5 V", C_5V), ("3.3 V", C_3V3), ("load current / ground", C_GND)]
    x = lx
    s.text(x, ly + 4, "Legend:", 12, INK, "bold")
    x += 64
    for label, color in items:
        s.line([(x, ly), (x + 34, ly)], color, 3)
        s.text(x + 42, ly + 4, label, 12, INK)
        x += 62 + 7.4 * len(label)
    s.save("wiring_diagram.svg")


# ============================================================================== driver stage
def driver_stage(p: dict[str, int]) -> None:
    s = Svg(1240, 640, "Driver stage and level shifting schematic")
    s.text(36, 42, "Driver stage and level shifting – schematic details", 20, INK, "bold")

    # ---- (a) low-side MOSFET switch --------------------------------------------------------------
    s.rect(30, 66, 560, 548, PAPER, LINE)
    s.text(48, 94, "(a) Low-side switch for pump and valves", 14.5, INK, "bold")
    s.text(48, 113, f"one stage per load: pump GPIO{p['PIN_PUMP']}, valve 1 GPIO{p['PIN_VALVE_1']}, "
                    f"valve 2 GPIO{p['PIN_VALVE_2']}", 12, MUTED)
    # rails
    s.line([(120, 160), (540, 160)], C_12V, 3)
    s.text(124, 150, "+12 V (fused)", 12.5, C_12V, "bold")
    s.line([(120, 560), (540, 560)], C_GND, 3)
    s.text(124, 582, "GND (star point)", 12.5, INK, "bold")
    # load + diode
    s.line([(380, 160), (380, 200)], INK, 2.2)
    s.rect(345, 200, 70, 90, PANEL, INK, 6, 2)
    s.text(380, 240, "PUMP /", 12, INK, "bold", "middle")
    s.text(380, 257, "VALVE", 12, INK, "bold", "middle")
    s.line([(380, 290), (380, 334)], INK, 2.2)
    s.line([(380, 180), (480, 180), (480, 237)], INK, 2.2)
    s.dot(380, 180, INK)
    s.diode(480, 245, "D1 flyback")
    s.text(495, 265, "1N5822 (pump)", 11, MUTED)
    s.text(495, 280, "1N4007 (valve)", 11, MUTED)
    s.line([(480, 253), (480, 312), (380, 312)], INK, 2.2)
    s.dot(380, 312, INK)
    # mosfet
    s.mosfet(380, 360, "Q1 IRLZ44N")
    s.text(392, 376, "logic-level N-MOSFET", 11, MUTED)
    s.line([(380, 386), (380, 560)], INK, 2.2)
    s.dot(380, 560, INK)
    # gate network
    s.line([(110, 360), (190, 360)], C_CTRL, 2.2)
    s.text(60, 340, "ESP32", 12.5, INK, "bold")
    s.text(60, 357, "GPIO", 12.5, INK, "bold")
    s.dot(110, 360, C_CTRL, 5)
    s.resistor(210, 360, "R1 220 Ω", color=C_CTRL)
    s.line([(228, 360), (350, 360)], C_CTRL, 2.2)
    s.dot(290, 360, C_CTRL)
    s.line([(290, 360), (290, 432)], C_CTRL, 2.2)
    s.resistor(290, 450, "R2 10 kΩ", vertical=True, color=C_CTRL)
    s.line([(290, 468), (290, 560)], C_CTRL, 2.2)
    s.dot(290, 560, INK)
    s.text(48, 476, "R1 limits the gate charging current.", 11.5, MUTED)
    s.text(48, 493, "R2 holds the gate LOW (load OFF) whenever", 11.5, MUTED)
    s.text(48, 510, "the GPIO is floating: boot, reset, flashing.", 11.5, MUTED)
    s.text(48, 527, "D1 absorbs the inductive kick at switch-off.", 11.5, MUTED)

    # ---- (b) dividers ------------------------------------------------------------------------------
    s.rect(620, 66, 590, 300, PAPER, LINE)
    s.text(638, 94, "(b) 5 V → 3.3 V voltage dividers", 14.5, INK, "bold")
    s.text(638, 113, "V(GPIO) = 5 V × R2 / (R1 + R2) = 3.33 V", 12, MUTED)

    def divider(x, y, src, r1, r2, gpio):
        s.text(x, y - 26, src, 12, INK, "bold")
        s.dot(x + 4, y + 10, C_SIGNAL, 5)
        s.line([(x + 4, y + 10), (x + 60, y + 10)])
        s.resistor(x + 80, y + 10, f"R1 {r1}")
        s.line([(x + 98, y + 10), (x + 230, y + 10)])
        s.dot(x + 150, y + 10)
        s.line([(x + 150, y + 10), (x + 150, y + 40)])
        s.resistor(x + 150, y + 58, f"R2 {r2}", vertical=True)
        s.ground(x + 150, y + 76)
        s.dot(x + 230, y + 10, C_SIGNAL, 5)
        s.text(x + 240, y + 14, gpio, 12, INK, "bold")

    divider(640, 166, "YF-S201 pulse (5 V)", "10 kΩ", "20 kΩ", f"GPIO{p['PIN_FLOW_SENSOR']}")
    divider(640, 276, "Ultrasonic ECHO (5 V)", "1 kΩ", "2 kΩ", f"GPIO{p['PIN_TANK_ECHO']}")
    s.text(960, 182, "slow pulses (≤ 500 Hz):", 11, MUTED)
    s.text(960, 197, "high values are fine", 11, MUTED)
    s.text(960, 292, "lower values keep the", 11, MUTED)
    s.text(960, 307, "echo edge sharp", 11, MUTED)

    # ---- (c) inputs with pull-ups --------------------------------------------------------------------
    s.rect(620, 386, 590, 228, PAPER, LINE)
    s.text(638, 414, "(c) Pull-ups and switch inputs", 14.5, INK, "bold")
    # DHT pull-up
    s.text(640, 446, "DHT22 data line", 12, INK, "bold")
    s.line([(700, 470), (700, 482)], C_3V3, 2.2)
    s.tag(682, 462, "3V3", C_3V3)
    s.resistor(700, 500, "10 kΩ", vertical=True)
    s.line([(700, 518), (700, 548)])
    s.dot(700, 548)
    s.line([(646, 548), (790, 548)])
    s.dot(646, 548, C_SIGNAL, 5)
    s.dot(790, 548, C_SIGNAL, 5)
    s.text(640, 572, "DATA", 11.5, INK)
    s.text(768, 572, f"GPIO{p['PIN_DHT']}", 12, INK, "bold")
    # switch input
    s.text(900, 446, "E-stop button / float switch", 12, INK, "bold")
    s.dot(906, 500, C_SIGNAL, 5)
    s.text(900, 486, f"GPIO{p['PIN_ESTOP_BUTTON']} / GPIO{p['PIN_TANK_FLOAT']}", 12, INK, "bold")
    s.line([(906, 500), (990, 500)])
    s.dot(990, 500, INK, 4)
    s.line([(990, 500), (1034, 480)], INK, 2.2)
    s.dot(1040, 500, INK, 4)
    s.line([(1040, 500), (1100, 500), (1100, 520)], INK, 2.2)
    s.ground(1100, 520)
    s.text(900, 560, "INPUT_PULLUP in firmware: open = HIGH,", 11.5, MUTED)
    s.text(900, 577, "pressed / tank empty = LOW. No resistor needed.", 11.5, MUTED)
    s.save("driver_stage.svg")


# ============================================================================== power distribution
def power_distribution() -> None:
    s = Svg(1290, 560, "Power distribution architecture")
    s.text(36, 42, "Power distribution architecture", 20, INK, "bold")
    s.text(36, 64, "Pump and valves take their current straight from the fused 12 V rail; the controller and "
                   "sensors run from a separately regulated 5 V rail.", 12.5, MUTED)

    s.block(40, 120, 190, 84, "12 V DC supply", "≥ 5 A (60 W)")
    s.block(290, 120, 130, 84, "Fuse F1", "5 A")
    s.line([(230, 162), (290, 162)], C_12V, 3.4)
    s.line([(420, 162), (500, 162)], C_12V, 3.4)
    s.dot(500, 162, C_12V, 5)
    s.text(432, 150, "12 V rail", 12, C_12V, "bold")

    # power branch
    s.line([(500, 162), (500, 110), (560, 110)], C_12V, 3.4)
    s.block(560, 76, 250, 68, "C1 1000 µF + pump driver Q1", "pump ≤ 3 A")
    s.line([(500, 162), (560, 162)], C_12V, 3.4)
    s.block(560, 154, 250, 68, "Valve drivers Q2, Q3", "≈ 0.3–0.6 A per valve")
    s.line([(810, 110), (880, 110)], INK, 2.4)
    s.block(880, 76, 300, 68, "12 V water pump", "+ flyback diode 1N5822")
    s.line([(810, 188), (880, 188)], INK, 2.4)
    s.block(880, 154, 300, 68, "Solenoid valves 1 and 2", "+ flyback diodes 1N4007")
    s.text(560, 246, "POWER SECTION – high, pulsed current", 11.5, C_12V, "bold")

    # logic branch
    s.line([(500, 162), (500, 344), (560, 344)], C_12V, 3.4)
    s.block(560, 304, 250, 80, "Buck converter LM2596", "12 V → 5.0 V, ≥ 2 A; C2 470 µF out")
    s.line([(810, 344), (850, 344)], C_5V, 3.4)
    s.dot(850, 344, C_5V, 5)
    s.line([(850, 344), (850, 317), (880, 317)], C_5V, 3.4)
    s.line([(850, 344), (850, 379), (880, 379)], C_5V, 3.4)
    s.text(812, 300, "5 V rail", 12, C_5V, "bold")
    s.block(880, 290, 300, 54, "ESP32 DevKit V1 (VIN)", "≈ 80 mA idle, 250 mA Wi-Fi peaks")
    s.block(880, 352, 300, 54, "YF-S201 + ultrasonic sensor", "≈ 15 mA + 30 mA")
    s.line([(1180, 317), (1210, 317), (1210, 474), (1180, 474)], C_3V3, 3.4)
    s.text(1220, 400, "3.3 V", 12, C_3V3, "bold")
    s.block(880, 440, 300, 68, "Soil probe, DHT22, BH1750, rain board", "3.3 V from the ESP32 regulator, ≈ 15 mA in total")
    s.text(560, 408, "LOGIC SECTION – clean, regulated supply", 11.5, C_5V, "bold")

    # ground + alternative
    s.rect(40, 300, 430, 208, "#fffaf0", "#e2c98f")
    s.text(56, 326, "Grounding and alternatives", 14, INK, "bold")
    for i, line in enumerate([
        "• One common ground: supply (–), buck GND, ESP32 GND and",
        "  the MOSFET sources meet at a single star point.",
        "• Option B – fully independent supplies: power the ESP32",
        "  from a USB 5 V adapter and the pump / valves from the",
        "  12 V supply. Join the two grounds once (MOSFET drivers),",
        "  or use an opto-isolated relay module and keep them",
        "  separate (set PUMP_ACTIVE_HIGH false for active-LOW boards).",
        "• Never power the pump from the ESP32 5 V / 3.3 V pins.",
    ]):
        s.text(56, 350 + i * 19, line, 12, INK)
    s.save("power_distribution.svg")


if __name__ == "__main__":
    mapping = pins()
    wiring_diagram(mapping)
    driver_stage(mapping)
    power_distribution()
