# Smart Irrigation with ML-Based Water Prediction

**IoT + Artificial Intelligence + Cloud Computing — engineering minor project**

An ESP32 controller measures soil moisture, weather at the plant, water flow and tank level.
A cloud backend stores the readings, a machine-learning model estimates how much water each
zone needs today, a decision engine checks that estimate against safety rules, weather and
user limits, and only then is the pump command sent back to the controller — which checks
it again with its own local rules before any water flows.

![System architecture](docs/diagrams/architecture.png)

## What is in this repository

| Folder | Contents |
|---|---|
| `frontend/` | Next.js 14 + React + TypeScript + Tailwind web application (dashboard, farms, devices, live sensors, irrigation control, water prediction, crop analysis with camera, analytics, notifications, settings) |
| `backend/` | FastAPI REST API (`/api/v1`), MQTT ingestion, decision engine, background workers, built-in device simulator, 100 automated tests |
| `ai_engine/` | Water-prediction pipeline (Random Forest, XGBoost, Gradient Boosting, FAO-56 ET baseline), crop-health screening (OpenCV), crop-identification training pipeline (PyTorch) |
| `firmware/` | ESP32 DevKit V1 firmware (PlatformIO / Arduino): sensors, actuators, communication, safety, storage |
| `database/` | PostgreSQL schema, ER diagram, crop seed data, optional row-level-security policies |
| `mqtt/` | Mosquitto configuration (TLS only, per-device credentials, topic ACL), certificate and user scripts |
| `deployment/` | Docker Compose stack, setup / start / test scripts for Windows and Linux |
| `docs/` | Architecture, installation, API, MQTT, database, ML, hardware (pin mapping, wiring and circuit diagrams, calibration, hardware tests), testing report, design decisions |
| `tests/` | Firmware host tests (C++), real-broker MQTT integration tests, ESP32 simulator, browser end-to-end test, benchmark |

## Install with one line (Windows)

Open PowerShell (Start menu → type *PowerShell* → Enter), paste this line and press Enter:

```powershell
powershell -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/abhi-gupta2005/smart-irrigation-ai/main/install.ps1 | iex"
```

It downloads the project into `SMART_IRRIGATION_AI` in your user folder, installs Python and
Node.js if they are missing (through the Windows package manager, after asking you), builds
the application, puts a *Smart Irrigation* shortcut on the desktop and opens
`http://localhost:3000`. Running the same line again later updates the installation and keeps
your data and settings. The line works while this GitHub repository is public.

## Quick start from a copy of this folder (no hardware needed)

1. Double-click **`setup.bat`**. It installs Python 3.13 and Node.js LTS with winget if they
   are missing, then the project's packages, and builds the web app (several minutes the
   first time).
2. Double-click **`start.bat`**. Two console windows open (backend and web app) and the
   browser opens `http://localhost:3000`.
3. Create an account, add a farm, a field with a crop and an irrigation zone, then go to
   **Devices → Register device** and tick **Simulated device (mock mode)**.

The quick start uses a SQLite file and the built-in device simulator, so the whole platform
can be demonstrated on one laptop. Everything a simulated device produces is labelled
**SIMULATED** in the interface, the exports and the database.

Full instructions — PostgreSQL, Docker, a real ESP32, the MQTT broker, Supabase, e-mail —
are in [`docs/INSTALLATION.md`](docs/INSTALLATION.md). A click-through of every screen is in
[`docs/USER_GUIDE.md`](docs/USER_GUIDE.md).

## What works today, and what is waiting for you

This table is deliberately blunt. Details and evidence are in [`docs/TESTING.md`](docs/TESTING.md).

| Part | State |
|---|---|
| Web app, REST API, database | Built and tested: 100 backend tests pass on SQLite and on PostgreSQL 16; a 14-step browser test passes against a fresh quick-start installation |
| Built-in device simulator (mock mode) | Built and tested. It mirrors the firmware's safety rules, but it is a simulation — its data is always labelled |
| MQTT path (TLS, device credentials, topic ACL, commands and acknowledgements) | Tested against a real Mosquitto 2.0.18 broker with a Python stand-in for the ESP32 |
| ESP32 firmware | Written in full. Its hardware-independent logic passes 210 checks on a PC and all 13 source files pass a compiler syntax check against stub headers. **It has not been compiled for the ESP32 or run on a board** (the build environment could not download the ESP32 toolchain). Expect some first-flash fixes |
| Sensors, pump, valves, wiring | Designed and documented, **never assembled or measured**. Follow `docs/hardware/HARDWARE_TESTING.md` step by step |
| Water-prediction model | Trained and evaluated, but on **simulated** FAO-56 water-balance data. The reported metrics describe that simulation, not accuracy on a real field |
| Crop-health screening | Works (colour and spot analysis). Tested on synthetic images only. It reports observations and possible causes, never a diagnosis |
| Crop identification | Training and inference code only. **No trained model is included**, so the app says "not active" until you train one on labelled photos |
| Weather (Open-Meteo) | Implemented; tested with recorded responses only, because the live service was not reachable from the build environment |
| Supabase Auth / Storage, SMTP e-mail | Implemented behind switches; Supabase tested with mocked HTTP only, SMTP never against a real server |
| Docker Compose | Configuration validated; images were not built (no Docker daemon in the build environment) |
| Windows scripts (`setup`, `start`, `install.ps1`, `push_to_github`) | The PowerShell scripts were run end to end with PowerShell 7 on Linux (install, test, start, one-link install from a local copy of the archive, publish to a stand-in for GitHub). **They have not been run on Windows**: the `.bat` launchers, installing Python / Node.js / Git through winget, the separate server windows, the desktop shortcut and `push_to_github.bat` itself are unproven. From the real installer link, only the download and unpack stage has been observed |

## Publishing changes to GitHub

This project lives at <https://github.com/abhi-gupta2005/smart-irrigation-ai>. To publish
later changes from your copy, double-click **`push_to_github.bat`**. It installs Git and the
GitHub command-line tool if needed, asks you to sign in to GitHub in your browser (a one-time
code; your password never passes through the script), commits what changed and pushes it.

Private files never leave your computer: `backend\.env`, `firmware\include\secrets.h`, MQTT
certificates and passwords, the local database and uploaded crop photos are excluded by
`.gitignore`, and the script stops if one of them would be published anyway.

## Safety model in one paragraph

Authority runs **hardware safety → user limits → agronomic rules → ML suggestion**. The model
can only propose an amount. The decision engine clamps it to the zone's limits and refuses to
run when the tank is low, a sensor is faulty, the controller is offline, an emergency stop is
latched or the daily limit is reached. The ESP32 then re-validates the command and supervises
the pump every 250 ms (maximum time, maximum volume, tank level, dry-run, emergency stop) in a
task that does not depend on Wi-Fi or the cloud. See [`docs/DECISION_ENGINE.md`](docs/DECISION_ENGINE.md).

## Documentation

| Document | Topic |
|---|---|
| [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) | The seven phases, what was built in each, what remains |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Components, data flows, security, mock mode vs. real hardware |
| [`docs/INSTALLATION.md`](docs/INSTALLATION.md) | Setup on Windows and Linux, PostgreSQL, Docker, broker, firmware, optional services |
| [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) | Walk-through of the web application with screenshots |
| [`docs/API.md`](docs/API.md) · [`docs/openapi.json`](docs/openapi.json) | REST API reference (86 operations) |
| [`docs/MQTT.md`](docs/MQTT.md) | Topics, payloads, command life cycle, broker security |
| [`docs/DATABASE.md`](docs/DATABASE.md) | Tables, relations, constraints, migrations, ER diagram |
| [`docs/DECISION_ENGINE.md`](docs/DECISION_ENGINE.md) | Operating modes and every safety check, in the cloud and on the controller |
| [`docs/ML_AND_AI.md`](docs/ML_AND_AI.md) | Dataset, features, models, measured results, limitations, retraining |
| [`docs/hardware/`](docs/hardware/) | Pin mapping, wiring and circuit diagrams, power, components, calibration, hardware test plan |
| [`docs/TESTING.md`](docs/TESTING.md) | Every test that was run, the results, and what was not tested |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Why things were built the way they were |
| [`docs/PRESENTATION_OUTLINE.md`](docs/PRESENTATION_OUTLINE.md) | Slide-by-slide outline and live-demo script for the project viva |

## Electrical safety

The design switches a **12 V DC** pump and valves. Do not connect mains-voltage equipment to
this circuit. Fit the fuse, the flyback diodes and the gate pull-down resistors shown in
[`docs/hardware/WIRING.md`](docs/hardware/WIRING.md), and test with the pump disconnected first.
