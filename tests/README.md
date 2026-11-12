# Cross-component tests

Unit tests live next to their code (`backend/tests`, `ai_engine/tests`). This folder holds
everything that spans components.

| Folder | What it tests | Needs |
|---|---|---|
| `firmware_host/` | Firmware safety rules, calibration, JSON codec and payloads compiled for the PC with sanitizers (210 checks); syntax check of all firmware sources against stub Arduino headers | g++ |
| `integration/` | Backend against a **real Mosquitto broker**: TLS, device credentials, ACL isolation, telemetry to database, command / acknowledgement round trip, Last-Will; plus a contract test between the firmware's C++ payload code and the backend's schemas | mosquitto, openssl, g++ |
| `simulator/` | `esp32_simulator.py`: a stand-in controller that connects to a real broker like the firmware does (flagged `"sim": true`) | a running broker |
| `e2e/` | `ui_smoke.mjs`: Playwright drives the web app through 14 steps and saves screenshots | running backend + web app, Playwright |
| `performance/` | `benchmark.py`: ingestion throughput and API latency, in-process | – |

```bash
tests/firmware_host/run.sh
tests/firmware_host/syntax_check.sh
python -m pytest tests/integration -q
node tests/e2e/ui_smoke.mjs ./e2e-output path/to/leaf.jpg
python tests/performance/benchmark.py
```

`deployment/scripts/run-tests.sh` runs every suite the machine can run. Results of the last
full run: `docs/TESTING.md`.
