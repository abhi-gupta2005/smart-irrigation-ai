# ESP32 pin mapping

Board: **ESP32 DevKit V1** (30-pin, ESP-WROOM-32, "DOIT" layout). All numbers are defined in
one place, `firmware/include/config.h`; the diagrams in this folder read them from that file.

| GPIO | Board label | Direction | Connected to | Firmware name | Notes |
|---|---|---|---|---|---|
| 34 | D34 | analog in | Capacitive soil probe AOUT | `PIN_SOIL_MOISTURE` | ADC1_CH6. Input-only pin, no internal pull-up |
| 35 | D35 | analog in | Rain board AO | `PIN_RAIN_ANALOG` | ADC1_CH7. Input-only pin |
| 25 | D25 | digital out | Rain board VCC | `PIN_RAIN_POWER` | The board is powered only while a sample is taken, which slows electrode corrosion |
| 4 | D4 | digital in/out | DHT22 DATA | `PIN_DHT` | 10 kΩ pull-up to 3.3 V |
| 21 | D21 | I²C SDA | BH1750 SDA | `PIN_I2C_SDA` | Default I²C bus; the GY-302 module has its own pull-ups |
| 22 | D22 | I²C SCL | BH1750 SCL | `PIN_I2C_SCL` | |
| 18 | D18 | digital in (interrupt) | YF-S201 pulse output | `PIN_FLOW_SENSOR` | Through a 10 kΩ / 20 kΩ divider (5 V → 3.3 V) |
| 16 | RX2 | digital out | Ultrasonic TRIG | `PIN_TANK_TRIG` | 3.3 V is enough to trigger HC-SR04 / JSN-SR04T |
| 17 | TX2 | digital in | Ultrasonic ECHO | `PIN_TANK_ECHO` | Through a 1 kΩ / 2 kΩ divider (5 V → 3.3 V) |
| 32 | D32 | digital in | Float switch to GND (optional) | `PIN_TANK_FLOAT` | Internal pull-up; enable with `TANK_FLOAT_INSTALLED true` |
| 26 | D26 | digital out | Pump MOSFET gate (Q1) | `PIN_PUMP` | 220 Ω series, 10 kΩ pull-down |
| 27 | D27 | digital out | Valve 1 MOSFET gate (Q2) | `PIN_VALVE_1` | 220 Ω series, 10 kΩ pull-down |
| 33 | D33 | digital out | Valve 2 MOSFET gate (Q3) | `PIN_VALVE_2` | 220 Ω series, 10 kΩ pull-down |
| 13 | D13 | digital in | Emergency-stop button to GND | `PIN_ESTOP_BUTTON` | Internal pull-up; pressed = LOW |
| 2 | D2 | digital out | On-board LED | `PIN_STATUS_LED` | Solid = online, slow blink = offline, fast blink = emergency stop latched |
| – | VIN | power in | 5 V from the buck converter | | |
| – | 3V3 | power out | Soil probe, DHT22, BH1750 | | From the on-board regulator; keep the total well below 200 mA |
| – | GND | ground | Star ground | | Both GND pins may be used |

## Why these pins

- **Analog inputs are on ADC1 (GPIO 32–39) only.** ADC2 shares hardware with the Wi-Fi radio
  and returns garbage while Wi-Fi is active.
- **GPIO 34–39 are input-only** and have no pull-up or pull-down resistors, which suits the
  two analog sensors.
- **Strapping pins are avoided for sensors and actuators.** GPIO 0, 2, 5, 12 and 15 are
  sampled at reset to choose the boot mode; a sensor or driver pulling one of them the wrong
  way can stop the board from booting. GPIO 2 is used only for the on-board LED, which is its
  normal role on this board.
- **GPIO 6–11 are not available** (connected to the flash chip). GPIO 1 and 3 are the USB
  serial port.
- **Outputs to the pump and valves are plain GPIOs with external pull-downs**, so the loads
  stay off while the pin is floating during reset and flashing.

## Free pins for extensions

GPIO 5, 12, 14, 15, 19, 23 and the input-only GPIO 36 (VP) and 39 (VN). Prefer 14, 19 and 23;
the others are strapping pins or input-only. A third valve, a second soil probe (GPIO 36 or
39) or an SHT31 on the existing I²C bus (address 0x44) fit without moving anything.

## Options in `config.h`

| Setting | Default | Meaning |
|---|---|---|
| `PUMP_ACTIVE_HIGH`, `VALVE_ACTIVE_HIGH` | `true` | `true` for the MOSFET stage in this design. Set `false` for an active-LOW relay board |
| `VALVE_COUNT` | 2 | Number of valves (1 or 2) |
| `TANK_FLOAT_INSTALLED` | `false` | Set `true` when the float switch is fitted |
| `HARD_MAX_DURATION_S`, `HARD_MAX_LITRES` | 1800 s, 500 L | Absolute limits per run that the cloud cannot raise |
| `DRY_RUN_GRACE_MS` | 10 000 | Time without flow before the pump is stopped |

## A note on the temperature and humidity sensor

The project brief allows a DHT22 or an SHT31. The firmware implements the **DHT22**. An SHT31
would connect to the I²C bus already used by the BH1750 (SDA 21, SCL 22) and needs a small
driver change in `firmware/src/sensors/Sensors.cpp`; that variant has not been written.
