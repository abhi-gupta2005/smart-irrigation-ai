# Decision engine and safety

Every irrigation run — whoever asks for it — passes through two independent gates:

1. the **cloud decision engine** (`backend/app/services/decision_engine.py`), and
2. the **controller's local safety rules** (`firmware/src/safety/SafetyRules.cpp`).

Neither trusts the other. The engine is a pure function with no database or network access,
so every rule below has a unit test (`backend/tests/test_decision_engine.py`); the firmware
rules are tested on a PC (`tests/firmware_host/test_safety_rules.cpp`).

## Order of authority

```
hardware safety  >  user-defined limits  >  agronomic rules  >  ML suggestion
```

The model's output is one input among eight. It can make the engine irrigate *less* or *not
at all*; it cannot raise a limit, skip a check or address the controller directly.

## Inputs

| # | Input | Source |
|---|---|---|
| 1 | Current sensor readings and their age | latest telemetry |
| 2 | ML water prediction | AI engine (`ml_predictions`) |
| 3 | Crop and growth stage | crop record of the field (used by the prediction) |
| 4 | Soil type | field (used by the prediction) |
| 5 | Weather forecast: rain probability and amount, next 24 h | Open-Meteo cache |
| 6 | Irrigation history: litres today, minutes since the last run, run in progress | irrigation events |
| 7 | User settings of the zone: thresholds and limits | zone |
| 8 | Hardware state: device assigned, online, emergency stop, sensor health | device |

## Operating modes

| Mode | Who starts a run | How much |
|---|---|---|
| **Manual** | The user, from the Irrigation page | The requested minutes (or litres) |
| **Scheduled** | The scheduler, at the times the user defined | The schedule's duration; skipped when the soil is already at the target |
| **AI-assisted** | The background cycle every 5 minutes, or "Run AI cycle now" | The model's estimate, clamped to the limits |

Switching the mode never bypasses a check. *Stop* and *Emergency stop* are always available
in every mode (manual override).

## Step 1 – How much water is requested?

- **Manual:** duration × the zone's flow rate (or the litres typed in).
- **Scheduled:** schedule duration × flow rate. Skipped when soil moisture ≥ target.
- **AI-assisted:**
  - soil moisture ≥ target → no irrigation;
  - model says irrigation is required → the predicted litres;
  - model unavailable or says "not required" but soil moisture is below the minimum → a
    conservative top-up of 25 % of the per-run limit;
  - otherwise → no irrigation.

## Step 2 – Rain deferral (automatic modes)

- Rain sensor wet → **deferred**.
- Forecast for the next 24 h: probability ≥ the zone's threshold (default 60 %) **and**
  amount ≥ the zone's threshold (default 3 mm) → **deferred**, unless the soil is critically
  dry (below 70 % of the minimum threshold).
- No forecast available → the rule is skipped and that fact is shown.

A manual run in the rain is allowed but shows a warning.

## Step 3 – Safety validation

| Check | Passes when | Manual | Scheduled / AI |
|---|---|---|---|
| `device_assigned` | a controller is assigned to the zone | blocks | blocks |
| `device_online` | the controller is online and reachable | blocks | blocks |
| `emergency_stop` | the emergency stop is not latched | blocks | blocks |
| `no_active_irrigation` | no run is in progress | blocks | blocks |
| `tank_level` | tank ≥ the zone's minimum (default 15 %) | blocks | blocks |
| `daily_water_limit` | today's consumption is below the daily limit | blocks | blocks |
| `tank_level` unknown | (sensor faulty or no fresh reading) | warning | blocks |
| `sensor_data_fresh` | latest reading younger than 10 minutes | warning | blocks |
| `rain_sensor` | no rain detected | warning | defers |
| `soil_sensor` | soil probe healthy with a valid value | – | blocks (AI) |
| `min_interval` | enough time since the last run for the water to infiltrate | – | blocks (AI) |
| `rain_forecast` | no significant rain expected | – | defers |

Warnings exist because a person standing at the field may know better than a stale sensor;
an unattended automatic run gets no such benefit of the doubt.

## Step 4 – Clamp to the limits

The amount is reduced to the smallest of: the request, the per-run volume limit, what is left
of the daily limit, and what the pump can deliver within the maximum run time. The controller
then receives **two** stop conditions:

- *time-driven* runs (manual minutes, schedules): stop after the time; volume cap = expected
  volume × 1.15 as a backup;
- *volume-driven* runs (manual litres, AI): stop at the measured volume; time limit = expected
  duration × 1.25 as a backup.

If less than 0.5 L or 5 s remains, nothing is sent.

## Outcome

| `action` | Meaning |
|---|---|
| `irrigate` | Approved: a command is issued |
| `skip` | Not needed (soil wet enough, nothing useful left within the limits) |
| `defer` | Postponed because of rain |
| `blocked` | A blocking safety check failed |

The full decision — every check with its result, the reasons in plain language, the linked
prediction — is stored with the irrigation event and shown on the Irrigation page.

## Second gate: the controller

The ESP32 applies its own rules to every command, with limits stored in its flash memory
(synchronised from the zone by `set_config`, clamped to compiled-in maxima):

| Rule | Behaviour |
|---|---|
| Command validation | Rejects when the emergency stop is latched, a run is active, the duration is zero, the valve number is invalid, the tank is low, or the command is expired or a duplicate |
| Hard limits | Duration ≤ 1800 s and volume ≤ 500 L per run, whatever the cloud sends |
| Run supervision (every 250 ms) | Stops at the time limit, at the volume limit, when the tank falls below the minimum, when the emergency stop is pressed |
| Dry-run protection | Pump on and flow below 0.3 L/min for 10 s → stop and `DRY_RUN` alert |
| Leak detection | Flow above 0.5 L/min for 30 s with the pump off → `LEAK` alert |
| Emergency stop | Push button or command; stops pump and valves, latched across reboots until cleared |
| Sequencing | Valve opens 0.5 s before the pump starts; the pump stops before the valve closes |
| Boot state | Outputs are driven off first; gate pull-down resistors hold them off while the ESP32 is in reset |
| Watchdog | The safety task and the main loop both feed a 15 s watchdog; a hang resets the controller, which boots into the safe (all off) state |

The safety task never touches the network, so a stalled Wi-Fi or TLS connection cannot delay
a pump stop.

### Offline fail-safe

When the cloud has been unreachable for 5 minutes the controller may irrigate by itself, but
only under all of these conditions:

- soil moisture is valid and below 80 % of the minimum threshold (critically dry);
- no rain is detected;
- the tank level is known and above the minimum;
- no emergency stop, no run in progress;
- at least one hour (or the zone's minimum interval, if longer) since the last run.

It then runs for at most 120 seconds, reports `LOCAL_IRRIGATION_START` / `_END` when the
connection returns, and the backend records the run with the trigger `local_failsafe`.

## What was verified

- 100 backend tests, including the engine's rule table, the full command path with the
  simulated controller, and the "empty tank blocks irrigation" case in the browser test.
- 97 firmware safety checks on a PC: validation, clamping, supervision, dry-run timing, leak
  timing, fail-safe conditions, duplicate detection.
- **Not verified:** the same rules running on a physical ESP32 with a real pump. The hardware
  test plan (`docs/hardware/HARDWARE_TESTING.md`) lists a test for each protection.
