# System architecture

![System architecture](diagrams/architecture.png)

*(Vector version: [`diagrams/architecture.svg`](diagrams/architecture.svg); regenerate with
`python docs/diagrams/generate_architecture.py`.)*

## Components

| Component | Technology | Responsibility |
|---|---|---|
| Controller | ESP32 DevKit V1, Arduino framework, FreeRTOS | Read and filter sensors, drive pump and valves, enforce local safety rules, talk MQTT over TLS, keep working without the cloud |
| MQTT broker | Eclipse Mosquitto 2 | Authenticated, encrypted transport between controllers and backend; per-device topic ACL |
| Backend | Python, FastAPI, SQLAlchemy 2, Alembic, paho-mqtt | REST API, MQTT ingestion, decision engine, background workers, notifications, reports |
| AI engine | scikit-learn, XGBoost, OpenCV, PyTorch | Water-requirement prediction, crop-health screening, crop identification |
| Database | PostgreSQL 16 (SQLite for the quick start) | 19 related tables, UUID keys, UTC timestamps |
| Web application | Next.js 14, React, TypeScript, Tailwind CSS, Recharts, Leaflet | Everything the user sees |
| Optional services | Supabase Auth and Storage, SMTP, Open-Meteo | Hosted authentication and image storage, e-mail, weather forecast |

## Data flows

### 1. Telemetry (controller → dashboard)

1. Every second the firmware samples soil moisture, rain, tank level and flow; every 2.5 s the
   DHT22 and BH1750. Values pass a median filter and the calibration functions.
2. Every 15 s (5 s while the pump runs) it publishes one JSON document to
   `smartirrigation/{device_id}/telemetry`.
3. The backend validates the topic and payload. A sensor value that is missing or outside its
   physical range is stored as `NULL` and listed in `invalid_fields`; the rest of the reading
   is kept, so one broken probe does not hide the others.
4. The reading is inserted into `sensor_readings`, the device's status and sensor-health flags
   are updated, and threshold alerts (low moisture, high temperature, tank empty) create
   notifications with a cool-down so they do not repeat every few seconds.
5. The web application polls the API every 5 seconds and redraws.

### 2. Irrigation command (dashboard → pump)

1. A manual click, a due schedule or the AI cycle creates an *irrigation request*.
2. The decision engine evaluates it (see `DECISION_ENGINE.md`). If any blocking check fails
   the request ends here with HTTP 409 and the list of failed checks.
3. The backend stores an `irrigation_events` row and a `device_commands` row with a unique
   `command_id`, an `issued_at` and an `expires_at`, **commits**, and only then publishes
   `pump_on` with a time limit and a volume limit.
4. The controller rejects duplicates and expired commands, validates the command against its
   own limits and sensor state, and answers `accepted` or `rejected` on the `ack` topic.
5. While the pump runs, the safety task checks every 250 ms: elapsed time, delivered volume,
   tank level, flow (dry-run), emergency stop.
6. When the run ends the controller sends `completed` (or `failed` with the reason) including
   the measured litres and duration. The backend closes the event and notifies the user.
7. A command that is never acknowledged is marked `expired` by a background worker.

### 3. AI-assisted cycle

Every 5 minutes (`AI_AUTO_INTERVAL_S`), for each zone in *AI-assisted* mode: collect the latest
readings, crop and soil data, irrigation history and the weather forecast → ask the AI engine
for a prediction → store it in `ml_predictions` → pass it to the decision engine as a
*suggestion* → continue with flow 2 if approved. The same cycle can be triggered by hand from
the Irrigation page, and "Evaluate now" shows the outcome without sending anything.

### 4. Crop photo analysis

The browser captures a camera frame (or the user uploads a file) → `POST /ai/analyses` stores
the image privately, creates an analysis row with status `pending` and returns immediately (HTTP 202) →
a background task assesses image quality, segments the plant, measures discolouration and
spots, and runs crop identification if a model is installed → the page polls until the status
is `completed` or `failed`.

## Mock mode and real-hardware mode

| | Mock mode | Real hardware |
|---|---|---|
| Switch | `SIMULATOR_ENABLED=true` | `MQTT_ENABLED=true` |
| Device | `SimulatedDevice` inside the backend process | ESP32 running the firmware |
| Transport | In-process message bus | Mosquitto broker over TLS |
| Payloads | Identical JSON, plus `"sim": true` | `"sim": false` |
| Labelling | `is_simulated` is stored on devices, readings and irrigation events; the UI shows a SIMULATED badge and a banner; CSV exports carry the flag | none |
| Water-saving figures | Never calculated from simulated runs | Calculated when a baseline exists |

Both modes can be on at the same time: a deployment can have real controllers and a simulated
one side by side. The simulated device applies the same safety rules as the firmware (tank
low, dry-run, limits, emergency stop) so the cloud logic can be demonstrated realistically,
but it is a Python model of the firmware, not the firmware itself.

## Backend structure

```
backend/app/
  api/v1/        route handlers (thin: validation, auth, call a service)
  schemas/       request and response models (Pydantic)
  services/      business logic: auth, irrigation, decision engine, prediction, weather,
                 crop analysis, analytics, reports, notifications, ingestion, commands
  repositories/  database access; every query is scoped to the owning user
  models/        SQLAlchemy tables
  security/      password hashing, tokens, device credentials, rate limiting
  mqtt/          topics, payload schemas, message bus, handlers
  simulator/     built-in device simulator (mock mode)
  workers/       background scheduler
  config/        settings and logging
```

Background jobs (each isolated: a failing job does not stop the others):

| Job | Interval | Purpose |
|---|---|---|
| `device_offline` | 20 s | Mark a device offline when nothing arrived for `DEVICE_OFFLINE_AFTER_S` (120 s) and notify |
| `command_expiry` | 10 s | Mark unacknowledged commands as expired, close their events |
| `schedules` | 30 s | Start due schedules for zones in scheduled mode |
| `ai_auto` | 300 s | Run the AI-assisted cycle for zones in AI mode |
| `weather_refresh` | 30 min | Refresh cached forecasts and raise rain-forecast notifications |

## Security

| Layer | Measure |
|---|---|
| Users | bcrypt password hashes; short-lived JWT access tokens; opaque refresh tokens stored only as hashes and rotated on every use; single-use verification and reset tokens; rate-limited auth endpoints |
| Data isolation | Every repository query filters by the owning user; a foreign ID returns 404 |
| Devices | Each controller has its own ID and a random 256-bit secret, shown once at registration; only a hash is stored |
| Transport | MQTT over TLS only (port 8883), no anonymous access; the broker ACL lets a device publish and subscribe only under its own ID |
| Commands | Unique ID, issue time, expiry time; duplicates and stale commands are dropped by the firmware; every command must be acknowledged |
| Secrets | Nothing is hard-coded. Server settings come from environment variables (`backend/.env.example`), device settings from `firmware/include/secrets.h` (git-ignored) |
| Images | Stored outside the web root under random names; served only through an authenticated endpoint that checks ownership |

HTTPS for the web application and API is expected to be provided by the hosting platform or a
reverse proxy in a real deployment; the development setup uses plain HTTP on localhost.

## Behaviour when something fails

| Failure | What happens |
|---|---|
| Internet / broker down | Firmware keeps sampling, buffers one reading per minute (4 hours), keeps all local protections, and after 5 minutes may run a short fail-safe irrigation if the soil is critically dry and the tank is known to be fine |
| Backend restarts | Devices reconnect; the retained status message and Last-Will restore online/offline state; pending commands expire instead of executing late |
| Sensor fault | Value stored as NULL, sensor flagged, notification raised; automatic irrigation is blocked when the soil or tank value is missing, manual runs show a warning |
| Pump runs dry | Firmware stops the pump after 10 s without flow and reports `DRY_RUN`; the event is recorded as aborted |
| Weather service unreachable | Cached forecast is used and marked stale; without any forecast the rain-deferral rule is skipped and the prediction is marked low-confidence |
| ML model missing or unloadable | The FAO-56 ET baseline answers instead, and the result says so |
