# Design decisions

The major choices, the alternatives that were considered and the reasons. Where a decision
was forced by something missing in the development environment, that is said plainly.

## 1. One monorepo with a shared AI package

The backend imports `ai_engine` directly (same Python process) instead of calling it as a
separate service. For a single-server academic project a second service would add deployment
and failure modes without benefit. The package boundary is kept clean (the engine knows
nothing about the database or HTTP), so it can be split out later.

## 2. Authentication behind a provider interface; local accounts by default

The brief names Supabase Authentication. A project that cannot start without a cloud account
cannot be demonstrated offline or tested automatically, so authentication is an interface
with two implementations: local accounts (bcrypt, JWT access tokens, rotating refresh tokens,
e-mail verification and password reset) and Supabase Auth. `AUTH_PROVIDER` selects one. The
same pattern is used for image storage (`STORAGE_PROVIDER`). The Supabase implementations are
tested against mocked HTTP only and are labelled as such.

## 3. PostgreSQL as the target, SQLite as a quick start

All models, constraints and the migration target PostgreSQL 16. Two small custom column types
(UTC timestamps, JSON with a `jsonb` variant) let the same models run on SQLite, which removes
the database server from the first-run experience. The full test-suite runs on both engines
so the quick start cannot quietly diverge.

## 4. Enumerations as CHECK constraints, not PostgreSQL ENUM types

Adding a value to a native ENUM needs special migration handling and does not exist in
SQLite. Text columns with CHECK constraints give the same integrity with simpler migrations.

## 5. Out-of-range sensor values become NULL instead of rejecting the message

One failed probe should not hide five good readings. The payload validator nulls the bad
field, lists it in `invalid_fields`, and the ingestion service raises a sensor-failure
notification. Structural errors (wrong device ID, invalid JSON) still reject the message.

## 6. Commit the command before publishing it

An acknowledgement can arrive within milliseconds. If the command were published before its
database row was committed, the acknowledgement handler could look for a row that does not
exist yet. Commands are therefore committed in state `pending`, published, and moved to
`sent` with a conditional update that cannot overwrite a faster acknowledgement.

## 7. The decision engine is a pure function

`decide()` takes plain data objects and returns a decision; it reads no database and calls no
network. This makes every rule testable in microseconds, makes "Evaluate now (no action)"
trivial, and guarantees that the same code path judges manual, scheduled and automatic runs.

## 8. Two stop conditions per run, with different margins

A run can be defined by time (the user asked for 2 minutes) or by volume (the model asked for
40 litres). The controller always receives both a time limit and a volume limit. For
time-driven runs the volume cap is 15 % above the expected volume; for volume-driven runs the
time limit is 25 % above the expected duration. The first version used identical limits for
both, which made it impossible to tell which one ended a run and made a mis-set flow rate cut
runs short.

## 9. Manual runs get warnings where automatic runs get blocks

A stale or missing sensor reading blocks scheduled and AI runs outright. For a manual run it
is shown as a warning, because the person at the field may be testing the pump precisely
because a sensor is broken. Hard protections (tank known to be low, emergency stop, device
offline, daily limit) block everyone, and the controller's own protections cannot be
overridden from anywhere.

## 10. The safety task on the ESP32 never touches the network

Sensors and pump supervision run in their own FreeRTOS task every 250 ms. Wi-Fi, TLS and
MQTT run in the main loop. Anything the safety task wants to report goes into a queue. A
TLS handshake that hangs for several seconds therefore cannot delay a pump stop.

## 11. PubSubClient with application-level reliability

PubSubClient is the most widely used ESP32 MQTT library and is small, but it publishes only
with QoS 0. Instead of adopting a heavier library, delivery is secured where it matters:
acknowledgements and alerts are retried from an outbox, commands are tracked by ID and expire,
and offline telemetry is buffered. A lost periodic reading is simply replaced by the next.

## 12. A dependency-free JSON codec in the firmware

The firmware builds and parses its few fixed message shapes with a small hand-written codec
instead of ArduinoJson. The reason is testability: the codec, the payload builders, the
calibration maths and the safety rules compile with a normal PC compiler, so they are covered
by host tests with sanitizers and by the cross-language contract test. This mattered doubly
because the ESP32 toolchain could not be downloaded in the development environment.

## 13. Offline fail-safe: short, rare and only when everything is known to be safe

Without the cloud the controller could do nothing (crop may die) or follow thresholds freely
(could empty the tank or flood on a broken probe). The chosen rule irrigates for at most
120 seconds, at most once an hour, only when the soil is critically dry, the probe is valid,
the tank is known to be fine and no rain is detected.

## 14. A built-in simulator that mirrors the firmware rules

Hardware was not available, and a platform that can only be shown with hardware is hard to
demonstrate and impossible to test automatically. The simulator speaks the same payloads
through the same ingestion code and applies the same protections. To keep it honest, the
`sim` flag travels with every message and is stored on devices, readings and events; the
interface, exports and savings calculations all respect it.

## 15. Training on simulated data, stated everywhere

No suitable measured data set exists for this combination of inputs. The options were to
claim accuracy from an unrelated public data set, to ship no model, or to train on a
transparent agronomic simulation and say so. The third was chosen. The label "trained on
simulated data; not field-validated" is in the report, the model metadata, every API response
and the prediction page.

## 16. A two-stage (hurdle) model instead of one regressor

The first model was a single regressor on millimetres per day. About four days in five need
no water, so a squared-error regressor smeared small positive amounts across dry-enough days
and ended with a *higher* MAE than the FAO-56 baseline. Splitting the task into "is irrigation
needed?" (classifier, threshold tuned on validation) and "how much?" (regressor on irrigation
days) fixed this and gives a probability that doubles as decision confidence.

## 17. Model selection on validation data only

XGBoost was selected by validation MAE. On the test split Gradient Boosting scored slightly
better. The selection was left unchanged and both numbers are reported, because switching
after seeing test results would turn the test set into a second validation set.

## 18. Crop health by classical image analysis, crop identification left untrained

A disease classifier needs thousands of labelled images and would invite confident wrong
diagnoses. Colour and spot analysis needs no training data, is explainable, and fits the
requirement to report observations rather than diagnoses. Crop identification genuinely needs
a trained network; without a data set the correct product behaviour is a clear "not trained"
state and a working training script, not a made-up classifier.

## 19. Polling instead of WebSockets for live data

The dashboard polls every 5 seconds. Controllers report every 15 seconds, so push delivery
would add infrastructure (connection management, authentication on sockets, scaling) without
a visible gain. The API is structured so that a WebSocket or SSE channel can be added later.

## 20. Water savings only against a declared baseline

"Saved 30 % water" is meaningless without a comparison. The zone has an optional
`baseline_daily_litres` (what the farmer used before). Savings are computed only when that
baseline exists, the period is at least 7 days, and the runs are real rather than simulated;
otherwise the page explains what is missing.

## 21. Charts: one measure per chart, no dual axes

Each sensor gets its own small chart with its own unit. Automatic axes are padded to whole
units so that a change of a few tenths of a degree does not look dramatic. Series colours are
fixed (blue, orange) and separate from the status colours and the brand green, so colour
never implies "good" or "bad" by accident.

## 22. What was deliberately left out

- **Over-the-air firmware updates** — valuable, but a security surface that deserves its own
  design.
- **Native mobile app** — the web app is responsive and uses the phone camera in the browser.
- **Multi-tenant organisations and roles** — each account owns its farms.
- **Mains-voltage switching** — outside the scope of a low-voltage student build.
- **SHT31 driver** — the DHT22 is implemented; the SHT31 alternative is described but not
  written.
