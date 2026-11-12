# Sensor calibration

Three sensors need calibration on your own hardware: the soil probe, the tank-level sensor and
the flow sensor. Calibration values are stored in the ESP32's flash memory (NVS) and survive
power loss and firmware updates. The defaults in `firmware/include/config.h` are only starting
points.

> These procedures follow from the firmware code. They have not been carried out on real
> sensors yet; note your own raw values in the table at the end.

## The serial calibration console

Connect the ESP32 by USB, open the PlatformIO serial monitor at **115200 baud** and type a
command followed by Enter.

| Command | Effect |
|---|---|
| `help` | List the commands |
| `status` | Firmware version, Wi-Fi / MQTT state, every sensor value with its raw reading and health, the active limits |
| `cal show` | Stored calibration values |
| `cal soil dry` | Store the present raw soil reading as 0 % |
| `cal soil wet` | Store the present raw soil reading as 100 % |
| `cal tank empty` | Store the present ultrasonic distance as "tank empty" |
| `cal tank full` | Store the present ultrasonic distance as "tank full" |
| `cal flow <n>` | Set the flow sensor's pulses per litre (50–5000) |
| `log` | Print the stored error log |

## 1. Capacitive soil moisture probe

The probe returns a voltage that **falls** as the soil gets wetter. The firmware converts the
raw ADC value linearly between two stored points:

```
moisture % = (raw − raw_dry) / (raw_wet − raw_dry) × 100       clamped to 0–100
```

The platform interprets 100 % as saturated soil and 0 % as completely dry, and converts the
percentage to volumetric water content using the soil type of the field. A calibration made
in the field's own soil is therefore better than one made in a glass of water.

**Procedure**

1. Let the probe settle in dry air for a minute, clean and dry. Type `cal soil dry`.
2. Fill a container with soil from the field and add water until it is saturated (water just
   standing on the surface). Insert the probe to the marked line, wait a minute, type
   `cal soil wet`. A glass of water gives a usable approximation if no soil is at hand —
   never immerse the electronics at the top of the board.
3. Type `cal show`. Expect a dry value around 2800–3200 and a wet value around 1200–1600 with
   a 3.3 V supply; the exact numbers differ from probe to probe.
4. Type `status` with the probe in moist soil: the percentage should lie plausibly between
   the two extremes.

**Fault detection.** A raw value near 0 or 4095, or far outside the calibrated span, is
treated as "probe disconnected or shorted": the reading is sent as `null`, the sensor is
flagged in the status message, and automatic irrigation is blocked. If a healthy probe is
flagged, repeat the calibration.

**Filtering.** Each sample is the mean of 16 ADC conversions, then a median filter removes
spikes and an exponential moving average smooths the percentage.

**Field tip.** After an irrigation and a day of drainage the soil is close to field capacity.
The reading at that moment is a good value for the zone's *target* threshold; the *Suggest*
button on the zone form proposes thresholds from the soil type and crop.

## 2. Tank level (ultrasonic)

The sensor measures the distance from the sensor face to the water surface:

```
level % = (empty_distance − distance) / (empty_distance − full_distance) × 100
```

**Procedure**

1. Mount the sensor at the top of the tank, pointing straight down, clear of the inlet stream.
2. With the tank at the lowest level you want to count as empty (keep the pump intake
   covered), type `cal tank empty`.
3. Fill the tank to its highest working level and type `cal tank full`. This level must be at
   least 25 cm below a JSN-SR04T (2 cm for an HC-SR04), because the sensor cannot measure
   closer than that.
4. `cal show` prints both distances. The firmware refuses a calibration in which the empty
   distance is not larger than the full distance.

If `status` prints "no valid echo", check the 5 V supply, the ECHO divider and that nothing
blocks the sound path. A missing echo marks the tank value invalid; with the level unknown,
automatic irrigation is blocked and the dry-run protection remains the last line of defence.

**Float switch.** If fitted (`TANK_FLOAT_INSTALLED true`), lower the float by hand and start a
short manual run from the web application: the controller must refuse it with the reason
`tank_low`.

## 3. Water flow sensor (YF-S201)

The nominal figure is 450 pulses per litre, but individual sensors and installations differ
by 10 % or more, and it changes with flow rate.

**Procedure**

1. Note `total` from `status` (litres counted since boot).
2. Run the pump into a measuring bucket until you have collected a known volume — at least
   5 litres, at the flow rate you will normally use.
3. Read `total` again. The difference is the *reported* volume.
4. Compute and store the corrected constant:

   ```
   new pulses per litre = current pulses per litre × reported litres ÷ measured litres
   ```

   Example: the firmware uses 450, reports 5.60 L, the bucket holds 5.00 L →
   450 × 5.60 ÷ 5.00 = 504 → `cal flow 504`.
5. Repeat once to confirm that the reported and measured volumes now agree within a few
   per cent.

Then enter the measured flow rate (litres per minute) in the zone settings of the web
application. The decision engine uses it to convert litres into pump time.

## 4. Rain sensor

The rain board has no console command; its two constants are in `config.h`:

| Constant | Default | How to find your value |
|---|---|---|
| `RAIN_RAW_DRY` | 4000 | raw value from `status` with a dry plate |
| `RAIN_RAW_WET` | 1500 | raw value with the plate covered in water |
| `RAIN_ON_PCT` / `RAIN_OFF_PCT` | 30 % / 15 % | wetness above which rain is reported / below which it clears (hysteresis) |

Sprinkle a few drops on the plate: `status` should show `rain 1` within seconds and return to
`rain 0` after the plate dries.

## 5. Sensors that need no calibration

- **DHT22** and **BH1750** are factory-calibrated. Compare them once against a room
  thermometer / hygrometer and a phone lux-meter app for a plausibility check.
- A DHT22 that returns no data is reported as a fault; check the pull-up resistor and wiring.

## Record of your calibration

| Sensor | Value | Date | Notes |
|---|---|---|---|
| Soil raw dry | | | |
| Soil raw wet | | | |
| Tank empty distance (cm) | | | |
| Tank full distance (cm) | | | |
| Flow pulses per litre | | | |
| Measured pump flow (L/min) | | | |
| Rain raw dry / wet | | | |
