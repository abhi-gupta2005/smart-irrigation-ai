# Component list and specifications

Electrical values are typical figures from the manufacturers' datasheets for the common
versions of each part. Modules from different sellers vary: check the part you actually
bought, especially supply voltage and current.

## Controller and sensors

| Part | Qty | Key specifications | Role |
|---|---|---|---|
| ESP32 DevKit V1 (ESP-WROOM-32, 30-pin) | 1 | Dual-core 240 MHz, Wi-Fi 802.11 b/g/n, 4 MB flash, 3.3 V logic, GPIO inputs ≤ 3.6 V, VIN 5 V, 12-bit ADC | Controller |
| Capacitive soil moisture sensor v1.2 / v2.0 | 1 per zone | Supply 3.3–5.5 V, about 5 mA, analog output that falls as the soil gets wetter, corrosion-resistant (no exposed electrodes) | Soil moisture |
| DHT22 / AM2302 | 1 | 3.3–5.5 V; temperature −40 to 80 °C, ±0.5 °C; humidity 0–100 %, ±2 to 5 %; one reading every 2 s at most | Air temperature and humidity |
| BH1750 light sensor (GY-302 module) | 1 | 3.0–5 V module supply, I²C address 0x23 (ADDR low), 1–65 535 lux, 1 lux resolution | Light intensity |
| Rain sensor (FC-37 or YL-83 plate with LM393 comparator board) | 1 | 3.3–5 V, analog (AO) and digital (DO) outputs; exposed copper tracks corrode under constant voltage, hence the switched supply | Rain detection |
| YF-S201 water flow sensor | 1 | 5–18 V, about 15 mA, hall-effect, 1–30 L/min, about 450 pulses per litre (frequency in Hz ≈ 7.5 × flow in L/min), accuracy about ±10 % before calibration, G½ thread, max 1.75 MPa | Flow and volume |
| Ultrasonic distance sensor: JSN-SR04T (waterproof probe) or HC-SR04 | 1 | 5 V; JSN-SR04T: about 30 mA, range about 25–450 cm; HC-SR04: about 15 mA, range 2–400 cm, not waterproof | Tank level |
| Float switch (optional) | 1 | Reed type, normally open, closes when the float drops | Redundant "tank empty" signal |
| Push button, normally open (preferably a red mushroom-head type) | 1 | Any low-voltage rating | Emergency stop |

## Power and actuators

| Part | Qty | Key specifications | Role |
|---|---|---|---|
| 12 V DC power supply | 1 | ≥ 5 A (60 W), regulated, short-circuit protected | Main supply |
| Blade or glass fuse with holder | 1 | 5 A | Protects the 12 V rail |
| LM2596 buck converter module | 1 | Input 4–35 V, adjustable output, up to 3 A (use ≤ 2 A continuously); set to 5.0 V | 5 V rail for logic |
| Logic-level N-MOSFET, IRLZ44N or IRLB8721 (TO-220) | 3 | IRLZ44N: 55 V, 47 A, gate threshold 1–2 V, on-resistance about 35 mΩ at 4 V gate drive | Low-side switches for pump and valves |
| 12 V DC water pump (diaphragm or submersible) | 1 | Choose by required flow and head; ≤ 3 A for this driver stage as drawn | Water delivery |
| 12 V solenoid valve, normally closed, ½" | 1–2 | About 0.3–0.6 A; check whether it needs minimum inlet pressure | Zone selection |
| Schottky diode 1N5822 | 1 | 40 V, 3 A | Flyback diode at the pump |
| Diode 1N4007 | 2 | 1000 V, 1 A | Flyback diodes at the valves |
| Electrolytic capacitor 1000 µF / 25 V | 1 | Low-ESR preferred | Bulk capacitor on the 12 V rail |
| Electrolytic capacitor 470 µF / 16 V | 1 | | Buck converter output |
| Ceramic capacitor 100 nF | 2 | | Decoupling near the ESP32 |

## Resistors (¼ W, 5 % or better)

| Value | Qty | Use |
|---|---|---|
| 220 Ω | 3 | Gate series resistors |
| 10 kΩ | 5 | Three gate pull-downs, DHT22 pull-up, upper resistor of the flow-sensor divider |
| 20 kΩ | 1 | Lower resistor of the flow-sensor divider |
| 1 kΩ | 1 | Upper resistor of the ECHO divider |
| 2 kΩ | 1 | Lower resistor of the ECHO divider |

## Mechanical and wiring

Breadboard or prototype PCB, screw terminal blocks, 0.75 mm² wire for the 12 V path, jumper
wires for signals, heat-shrink tubing, a splash-proof enclosure with cable glands, hose and
fittings matching the pump, valves and flow sensor (½"), a water tank.

## Heat check for the MOSFET

Power lost in the switch is I² × R. With an IRLZ44N driven from 3.3 V allow for about 50 mΩ
(the datasheet value at 4 V is 35 mΩ; lower gate voltage means higher resistance):

- 2 A pump: 2² × 0.05 = 0.2 W — no heat sink needed.
- 3 A pump: 3² × 0.05 = 0.45 W — warm; a small clip-on heat sink is sensible.

For pumps above 3 A, or if the MOSFET gets hot to the touch, use a MOSFET specified at
2.5–3.3 V gate drive or a gate-driver / relay stage.

## Current budget of the logic side

| Consumer | Supply | Current |
|---|---|---|
| ESP32 | 5 V (VIN) | about 80 mA average, peaks around 250 mA and short bursts above that while transmitting |
| YF-S201 | 5 V | about 15 mA |
| Ultrasonic sensor | 5 V | 15–30 mA |
| Soil probe, DHT22, BH1750 | 3.3 V | about 5 + 1.5 + 0.2 mA |
| Rain board | GPIO 25 | a few mA while sampling. If your board draws more than about 12 mA (two LEDs lit), remove its power LED or switch it with a small transistor |

Total well under 0.5 A, so the 2 A buck converter has ample margin.
