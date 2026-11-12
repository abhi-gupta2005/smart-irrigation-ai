# Testing report

Last full run: **11–12 November 2026**, on the final source tree.

Environment: Ubuntu 24.04, Python 3.13.18, Node.js 22.23, PostgreSQL 16.15, Mosquitto 2.0.18,
g++ 13.3, Chromium driven by Playwright 1.63, PowerShell 7.4.6. No ESP32 board, no sensors,
no Windows machine, no Docker daemon, restricted internet access.

## Summary

| Suite | What it exercises | Result |
|---|---|---|
| Backend (`backend/tests`) on SQLite | API, auth, isolation, ingestion, decision engine, irrigation flow, analytics, notifications | **100 passed** |
| Backend on PostgreSQL 16 | the same suite on the target database | **100 passed** |
| AI engine (`ai_engine/tests`) | FAO-56 formulas, training pipeline, registry, fallback, crop-health screening, classifier pipeline | **26 passed** (25 + 1 skipped when PyTorch is not installed) |
| Firmware host tests (`tests/firmware_host`) | safety rules, calibration, JSON codec, payloads, ring buffer — compiled with `-Werror` and address / undefined-behaviour sanitizers | **210 checks, 0 failures** (97 + 113) |
| Firmware syntax check | all 13 firmware sources against stub Arduino headers | **passed** |
| MQTT integration (`tests/integration`) | backend ↔ real Mosquitto over TLS; firmware ↔ backend payload contract | **9 passed** |
| Browser end-to-end (`tests/e2e`) | the real web app against the real backend with a simulated controller | **14 of 14 steps**, on PostgreSQL and on a fresh SQLite quick start; no failed request, no console error |
| Web app build | type check, lint, production build (20 routes) | **passed**, no warnings |
| Database migration | upgrade, downgrade, re-upgrade, `alembic check` on PostgreSQL 16 and SQLite | **passed**, no drift |
| Clean installation (bash) | fresh copy → `setup.sh` → `run-tests.sh` → `start.sh` → browser test | **passed** |
| Clean installation (PowerShell 7 on Linux) | fresh copy in a folder with spaces in its name → `setup.ps1` → `run-tests.ps1` → `start.ps1` → browser test | **passed** (100 + 25 tests, 14 of 14 browser steps) |
| One-line installer | `irm …/install.ps1 \| iex` against a local web server holding the archive that Git produces for this repository: download, unpack, setup, start, browser test; second run as an update | **passed**; settings and database kept on update |
| Publish to GitHub script | `push-to-github.ps1` against a local stand-in for GitHub: first publish, later change, nothing to do, staged secret, source hidden by an ignore rule, wrong account | **passed**: 332 files published, 0 private files, both safety stops work |
| Publication on GitHub (12 November 2026) | `abhi-gupta2005/smart-irrigation-ai` was created and pushed with Git from the owner's computer after the owner approved a GitHub sign-in code. Checked through the GitHub API and by anonymous download | **done**: 332 files, 0 private files, commit identical to the local one, `install.ps1` and the archive download without signing in |
| One-line installer from the real link | the real command with PowerShell 7 on Linux against GitHub | **download and unpack passed** (332 files, folder name with a space). Setup then stopped as designed, because that machine only had Python 3.10. The full run on Windows is still open |

## What each suite covers

### Backend — 100 tests

| File | Focus |
|---|---|
| `test_auth.py` | Registration, login, refresh-token rotation and reuse, logout, e-mail verification, password reset, profile, settings |
| `test_farms.py` | Farms, fields, crops, zones; validation; a second user receives 404 for everything that is not theirs |
| `test_devices_ingestion.py` | Device registration and credentials, telemetry validation (out-of-range values become NULL), status, alerts, offline detection, command expiry |
| `test_decision_engine.py` | Every rule of the decision engine in isolation: modes, thresholds, rain deferral, each safety check, clamping, margins |
| `test_irrigation_flow.py` | Manual, scheduled and AI-assisted runs through the full command path with the simulated controller: acknowledgements, dry-run abort, tank-low block, emergency stop, limits |
| `test_weather_predictions.py` | Weather parsing and caching with recorded responses, stale fallback, prediction service, model fallback |
| `test_ai_analysis.py` | Image upload validation, asynchronous analysis, ownership, deletion |
| `test_analytics_notifications.py` | Dashboard, summaries, CSV and PDF export, water-savings conditions, notification preferences, e-mail switch |
| `test_integrations.py` | Supabase Auth and Storage against mocked HTTP, storage path traversal, MQTT topic and payload contract, rate limiting, OpenAPI document |

### Firmware host tests — 210 checks

The modules that contain decisions — not the ones that touch pins — are plain C++ and compile
on a PC. Covered: command validation and rejection reasons, clamping of cloud limits to hard
limits, run supervision (time, volume, tank, emergency stop), dry-run and leak timing,
offline fail-safe conditions, duplicate-command detection, two-point calibration, tank
geometry, rain hysteresis, flow pulse conversion, JSON parsing of valid, malformed and hostile
input, payload building within buffer limits, ring-buffer wrap-around.

### MQTT integration — 9 tests against a real broker

A Mosquitto instance is started with the project's own configuration style (TLS, password
file, ACL) on a free port, with freshly generated certificates.

1. Telemetry published over TLS reaches the database.
2. An irrigation command travels backend → broker → device and the acknowledgements travel back.
3. Unauthenticated and unencrypted clients are refused.
4. The ACL isolates devices: forged telemetry is dropped, foreign messages are invisible, a
   device cannot inject commands.
5. Last-Will marks a crashed device offline.
6. The system-status endpoint reports the live broker connection.
7. Every payload built by the firmware's C++ code passes the backend's validators.
8. Every reason string the firmware can send is known to the backend.
9. Every command the backend publishes is understood by the firmware's parser.

The "device" in tests 1–6 is `tests/simulator/esp32_simulator.py`, not an ESP32.

### Browser end-to-end — 14 steps

1. Register an account
2. Create a farm with a location
3. Add a field, a crop and an irrigation zone (with suggested thresholds)
4. Register a simulated controller
5. Dashboard shows live simulated readings
6. Live sensor page shows readings and history charts
7. Manual irrigation: start, acknowledgement, completion
8. Safety interlock: an empty tank blocks irrigation
9. Water prediction with explanation and model comparison
10. AI-assisted cycle validated by the safety engine
11. Crop photo upload and analysis report
12. Analytics, CSV and PDF export, notifications, settings
13. Sign out and sign in again
14. Phone-sized layout without horizontal scrolling

The test fails on any API response with an error status (other than the deliberate 401 / 409),
any page or script that does not load, and any browser console error. Screenshots from this
run are in `docs/screenshots/`.

## Performance (single process, development machine with 2 CPU cores)

`python tests/performance/benchmark.py`, 3,000 telemetry messages and 100 requests per endpoint,
measured in-process (no network hop):

| Measurement | SQLite | PostgreSQL 16 |
|---|---|---|
| Telemetry ingestion (validate + insert, one transaction each) | 361 messages/s | 185 messages/s |
| `GET /analytics/dashboard` | 8.6 ms median / 15.5 ms p95 | 22.3 / 30.5 ms |
| `GET /sensors/latest` | 5.2 / 8.1 ms | 9.2 / 12.2 ms |
| `GET /sensors/history` (3,000 readings) | 56.8 / 169 ms | 55.5 / 166 ms |
| `GET /irrigation/zones/{id}/state` | 7.2 / 10.4 ms | 14.6 / 17.7 ms |
| `GET /analytics/summary` | 58.2 / 167 ms | 62.0 / 180 ms |
| `POST /predictions/zones/{id}` (model inference + explanation) | 38.3 / 54.8 ms | 44.2 / 55.8 ms |

One controller sends a message every 5 to 15 seconds, so a single backend process has a wide
margin for a project-scale installation. This is a measurement on one small machine, not a
capacity guarantee, and it is not a concurrent load test.

## What was NOT tested

These are the gaps. Each is also flagged where it matters in the code or documentation.

| Not tested | Why | What it means for you |
|---|---|---|
| **Firmware compiled for the ESP32** | The PlatformIO package registry was unreachable | The first `pio run` may show compile errors that the stub-based syntax check could not catch (library API details, include paths) |
| **Anything on physical hardware:** sensors, ADC ranges, pump, valves, MOSFET stage, power supply, timing on the real chip | No hardware was available | Follow `docs/hardware/HARDWARE_TESTING.md`; treat the wiring as an unverified design |
| **ESP32 ↔ broker TLS handshake** | No board | Certificate handling and memory use on the device are unproven |
| **Live Open-Meteo responses** | The service was not reachable from the build network | Parsing is tested with recorded responses in the documented format; verify on first run that weather appears for a farm with coordinates |
| **Live Supabase Auth and Storage** | No Supabase project | Tested against mocked HTTP only |
| **Sending e-mail through an SMTP server** | No mail server | The code path that talks to SMTP has never delivered a message |
| **Docker images** | No Docker daemon | `docker compose config` passes; the commands the images run were exercised directly, the images themselves were not built |
| **The scripts on Windows itself** | No Windows machine | The PowerShell logic ran under PowerShell 7 on Linux. Not exercised: Windows PowerShell 5.1, the `.bat` launchers, installing Python / Node.js / Git / GitHub CLI through winget, separate server windows, the desktop shortcut |
| **`push_to_github.bat` against the real GitHub** | The first publication was made directly with Git, not with this script | The script's Git steps were tested against a local repository and a stand-in for the `gh` tool; its `gh` sign-in and the winget installs have never run |
| **The corrected start step on Windows** | Reported by the owner, fixed afterwards | On 12 November 2026 the owner ran the one-line installer on a Windows PC (Windows PowerShell 5.1). Download, setup, package installation and the build completed. The web-app window then failed with "npm.cmd is not recognized", because Node.js had just been installed and the already-open window did not have it on its PATH. The start scripts now re-read the PATH first. That fix has not been re-run on Windows yet; starting from a newly opened window (desktop shortcut or `start.bat`) avoids the problem either way |
| **The application on Windows, macOS, Safari, Firefox** | Tested on Linux with Chromium | Standard libraries are used throughout, but browser- or OS-specific issues are possible |
| **Camera capture** | Headless test browser has no camera | The upload path is tested; `getUserMedia` capture is not |
| **Water model on real field data** | None exists | All ML metrics come from simulation |
| **Crop-health screening on real plant photographs** | No labelled images | Tested on synthetic images only; no accuracy figure exists |
| **Crop identification on real crops** | No data set, no trained model | Only the pipeline is tested, with synthetic colour patches |
| **Concurrent load, long-running stability, security penetration testing** | Out of scope | Do not treat the rate limiter or the benchmark as proof of production readiness |

## Defects found by testing and fixed

A sample of what the tests caught during development:

- The first ML model (a single regressor) was **worse** than the FAO-56 baseline; replaced by
  a two-stage model.
- The decision engine used the same number for the time limit and the volume limit, so runs
  ended on the wrong condition; separate margins were introduced.
- The crop-health analyser counted bare soil as "brown tissue"; brown is now measured only
  inside the leaf region.
- The backend rewrote the broker's password file with permissions that locked the broker out;
  it now rewrites in place.
- Python 3.13 rejected the first generated certificates as non-compliant; the certificate
  script now adds the required extensions.
- A reading from a just-registered device produced an empty-looking chart (a line needs two
  points); a single reading is now drawn as a dot.
- Auto-scaled charts exaggerated changes of a few tenths; axes are now padded to whole units.
- The browser test itself ignored failed script loads; it now fails on them.
- Rehearsing the GitHub publication showed that a `.gitignore` rule (`storage/`) also hid the
  Python package `app/services/storage/`: the published copy would not have started. The rule
  is now anchored, and the publish script refuses to commit when a rule hides source code.
- The publish script crashed when Git had no user name configured (an empty command output
  is `null` in PowerShell); fixed and covered by the stand-in test.
- First run on a real Windows PC: after setup had installed Node.js, the web-app window could
  not find `npm.cmd`, because a window that is already open keeps its old PATH. `start.ps1`,
  `run-server.ps1`, `setup.ps1` and `install.ps1` now add what Windows has registered since.

## How to repeat the tests

```bash
deployment/scripts/run-tests.sh                 # backend, AI engine, firmware host, MQTT integration
TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/smartirrigation_test \
    deployment/scripts/run-tests.sh             # backend suite on PostgreSQL

deployment/scripts/start.sh &                   # then, in another terminal:
node tests/e2e/ui_smoke.mjs ./e2e-output path/to/leaf.jpg

python tests/performance/benchmark.py
```

On Windows without WSL, `deployment\scripts\run-tests.ps1` runs the backend and AI-engine
suites.

The installer and publish rehearsals are not packaged as a script; they consist of serving
`git archive --format=zip --prefix=smart-irrigation-ai-main/ HEAD` from a local web server and
setting `SMART_IRRIGATION_ZIP_URL` (installer), and of putting a fake `gh` on the `PATH` and
setting `SMART_IRRIGATION_REMOTE_URL` to a local bare repository (publish script).
