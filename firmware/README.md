# ESP32 firmware

Controller firmware for the ESP32 DevKit V1 (Arduino framework, PlatformIO).

> **Status:** the hardware-independent logic passes 210 host-side checks and every source
> file passes a compiler syntax check against stub headers, but this firmware has **not been
> built with the ESP32 toolchain or run on a board**. Expect to fix small compile errors on
> the first `pio run`.

```
include/config.h            pins, limits, timing, calibration defaults
include/secrets.example.h   copy to secrets.h: Wi-Fi, broker, device credentials, CA certificate
src/main.cpp                tasks, outbox, offline buffer, serial console
src/core/                   shared types, dependency-free JSON codec
src/sensors/                drivers, median / EMA filters, calibration maths
src/actuators/              pump and valve control
src/communication/          Wi-Fi, MQTT over TLS, payload building and parsing, device identity
src/safety/                 safety rules (pure logic) and the safety monitor
src/storage/                NVS configuration and calibration, error log, ring buffer
```

## Build and flash

1. Install VS Code with the PlatformIO IDE extension and open this folder.
2. `cp include/secrets.example.h include/secrets.h` and fill it in (the web application shows
   the device block when you register a device; paste `mqtt/certs/ca.crt` into `MQTT_CA_CERT`).
3. Check `include/config.h` against your wiring.
4. `pio run -t upload`, then `pio device monitor` (115200 baud).

Libraries (downloaded by PlatformIO): PubSubClient, DHT sensor library, Adafruit Unified
Sensor, BH1750.

## How it runs

- **Safety task, every 250 ms:** read sensors, supervise the pump (time, volume, tank, dry
  run, emergency stop), detect leaks, apply the offline fail-safe rule. It never uses the
  network.
- **Main loop:** Wi-Fi and MQTT (re)connection, command reception, telemetry every 15 s (5 s
  while pumping), status every 60 s, outbox for acknowledgements and alerts, offline buffer
  (one reading per minute, 4 hours), serial console.
- **Watchdog:** 15 s on both tasks.
- **Boot:** outputs are driven off before anything else.

Serial console: `status`, `log`, `cal show`, `cal soil dry|wet`, `cal tank empty|full`,
`cal flow <pulses-per-litre>`, `help`.

## Host tests (no board needed)

```bash
tests/firmware_host/run.sh            # 97 safety-rule checks + 113 codec / calibration checks
tests/firmware_host/syntax_check.sh   # compiles all 13 sources against stub Arduino headers
```

More: `docs/hardware/`, `docs/MQTT.md`, `docs/DECISION_ENGINE.md`.
