# Hardware test plan

> **Nothing in this plan has been carried out yet.** The firmware logic was tested on a PC
> and the cloud path with simulated controllers, but no ESP32, sensor, pump or valve was
> available during development. This is the checklist for the first build. Fill in the
> "Result" column as you go; it becomes the hardware section of your project report.

Tools: multimeter, USB cable, a bucket and measuring jug, a 12 V lamp or LED with resistor as
a dummy load, the serial monitor (115200 baud).

## Stage 0 – Before applying power

| # | Check | Expected | Result |
|---|---|---|---|
| 0.1 | Visual inspection against `WIRING.md` | Every connection matches; diode stripes face +12 V; electrolytic capacitor polarity correct | |
| 0.2 | Continuity: all grounds to the star point | < 1 Ω | |
| 0.3 | Resistance between 12 V rail and ground (supply disconnected) | Not a short circuit (rises as the capacitor charges) | |
| 0.4 | Each MOSFET gate to ground | about 10 kΩ (the pull-down) | |
| 0.5 | Pump and valves **disconnected** for stages 1–4 | | |

## Stage 1 – Power rails (ESP32 not inserted)

| # | Check | Expected | Result |
|---|---|---|---|
| 1.1 | 12 V rail after the fuse | 11.5–12.6 V | |
| 1.2 | Buck converter output, adjusted | 5.0 V ± 0.1 V | |
| 1.3 | Flow-sensor divider output with 5 V applied to its input | 3.2–3.4 V | |
| 1.4 | ECHO divider output with 5 V applied to its input | 3.2–3.4 V | |

## Stage 2 – Controller alone

| # | Check | Expected | Result |
|---|---|---|---|
| 2.1 | Build the firmware (`pio run`) | Compiles. Record and fix any errors — this is the first real ESP32 build | |
| 2.2 | Flash and open the serial monitor | Boot messages, no reset loop | |
| 2.3 | `status` | Firmware version, `wifi=1` after a few seconds | |
| 2.4 | 3V3 pin under load | 3.2–3.4 V | |
| 2.5 | MOSFET gates during reset (hold EN / press reset) | 0 V — the loads would stay off | |
| 2.6 | Status LED | Slow blink while offline, solid once MQTT is connected | |

## Stage 3 – Sensors, one at a time

| # | Sensor | Test | Expected | Result |
|---|---|---|---|---|
| 3.1 | Soil probe | In air, then in water | Raw value high in air, low in water; `ok` | |
| 3.2 | Soil probe fault | Unplug AOUT | Flagged `FAULT`, value `null` in telemetry | |
| 3.3 | DHT22 | Breathe on it | Humidity rises; temperature plausible | |
| 3.4 | BH1750 | Cover, then shine a torch | Near 0 lux, then thousands | |
| 3.5 | Rain board | Drops of water on the plate | `rain 1`, back to `rain 0` when dry | |
| 3.6 | Flow sensor | Blow through it or pour water | Flow > 0, `total` increases | |
| 3.7 | Ultrasonic | Hold a flat object at 30 cm and 60 cm | Distances within about 1 cm | |
| 3.8 | Emergency button | Press | LED blinks fast, `estop=1`; stays latched after a reset | |
| 3.9 | Calibration | Carry out `SENSOR_CALIBRATION.md` | Values stored (`cal show`) and kept after power-off | |

## Stage 4 – Outputs with a dummy load

Connect a 12 V lamp (or LED with resistor) in place of the pump and of each valve.

| # | Test | Expected | Result |
|---|---|---|---|
| 4.1 | Manual 10-second run from the web app | Valve lamp on first, pump lamp about 0.5 s later; pump lamp off first at the end | |
| 4.2 | Press reset during a run | Both lamps go off immediately and stay off after the reboot | |
| 4.3 | Disconnect USB / power during a run, reconnect | Lamps off; the run is not resumed | |
| 4.4 | MOSFET temperature after 5 minutes on | Cold with the lamp load | |
| 4.5 | Because no water flows, the dry-run protection | Pump lamp goes off after about 10 s, `DRY_RUN` alert appears in the app | |

Test 4.5 is expected: without flow the firmware must stop the pump. It doubles as the first
proof that the protection works.

## Stage 5 – Water

Connect the real valves and pump with hoses, tank filled, outlet into a bucket.

| # | Test | Expected | Result |
|---|---|---|---|
| 5.1 | Valve: start a 10-second manual run and listen | The valve clicks open about half a second before the pump starts | |
| 5.2 | Manual run of 30 s | Water flows; flow reading stable; acknowledgement `completed` with litres | |
| 5.3 | Measured volume vs. reported litres | Within a few per cent after flow calibration | |
| 5.4 | 12 V rail while the pump starts | Dip of less than about 1 V; ESP32 does not reset | |
| 5.5 | MOSFET Q1 temperature after 5 minutes of pumping | Warm at most | |
| 5.6 | No drips with everything off for 10 minutes | No `LEAK` alert, valves tight | |

## Stage 6 – Protections with water

| # | Protection | How to provoke it | Expected | Result |
|---|---|---|---|---|
| 6.1 | Dry run | Close the suction side or lift the intake out of the water briefly during a run | Pump stops after about 10 s; `DRY_RUN` alert; event marked as aborted | |
| 6.2 | Tank low (start) | Lower the tank below the minimum, start a manual run | Blocked in the app ("Tank level …"); if sent anyway the controller answers `rejected: tank_low` | |
| 6.3 | Tank low (during a run) | Let the level fall below the minimum while pumping | Pump stops; ack `failed: tank_low` | |
| 6.4 | Emergency stop | Press the button during a run | Immediate stop; app shows the emergency stop; new runs blocked until cleared | |
| 6.5 | Emergency stop from the app | "Emergency stop" on the Irrigation page | Same as 6.4 | |
| 6.6 | Maximum duration | Set the zone limit to 30 s, request 2 minutes | Run is planned for 30 s and stops there | |
| 6.7 | Maximum volume | Set a per-run volume limit below what the time would deliver | Run stops at the volume limit (`reason: volume`) | |
| 6.8 | Leak detection | With the pump off, let water run through the flow sensor for more than 30 s | `LEAK` alert | |
| 6.9 | Duplicate / expired command | Switch the controller off, send a run, switch it on after more than 2 minutes | Command shows `expired`; nothing runs when the controller returns | |
| 6.10 | Watchdog | (Optional) add a deliberate endless loop in a test build | Controller resets after 15 s with the outputs off | |

## Stage 7 – Connectivity and offline behaviour

| # | Test | Expected | Result |
|---|---|---|---|
| 7.1 | Telemetry | Readings appear in *Live sensors* every 15 s, not labelled simulated | |
| 7.2 | Wrong device secret in `secrets.h` | Broker refuses the connection; device stays offline in the app | |
| 7.3 | Switch the router off for 10 minutes | LED slow blink; sampling continues; after reconnecting, buffered readings arrive marked as buffered | |
| 7.4 | Power-cycle the controller | Shown offline (Last-Will), then online again | |
| 7.5 | Offline fail-safe | With the router off and the probe in dry soil (below 80 % of the minimum threshold), wait 5 minutes | One run of at most 120 s; afterwards an irrigation event with trigger "local failsafe" | |
| 7.6 | Offline with rain or low tank | Repeat 7.5 with a wet rain plate, then with a low tank | No run | |
| 7.7 | Scheduled mode | Create a schedule a few minutes ahead | Run starts at the time; skipped if the soil is above the target | |
| 7.8 | AI-assisted mode | Switch the zone to AI-assisted, soil below the minimum | Prediction logged; decision with all checks; run within the limits | |

## Acceptance

The controller is ready for unattended operation only when every protection in stage 6 has
been observed to work on your hardware. Until then, do not leave it running with water
connected.
