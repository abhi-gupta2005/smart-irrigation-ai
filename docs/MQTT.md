# MQTT communication

MQTT is the only channel between a controller and the cloud. The same messages are used by
the firmware (`firmware/src/communication/Payloads.cpp`), the backend
(`backend/app/mqtt/payloads.py`), the built-in simulator and the stand-alone Python simulator.
A cross-language test (`tests/integration/test_firmware_contract.py`) feeds payloads built by
the firmware's C++ code into the backend's validators and backend commands into the firmware
parser, so the two sides cannot silently drift apart.

## Topics

| Topic | Direction | Retained | Content |
|---|---|---|---|
| `smartirrigation/{device_id}/telemetry` | device → cloud | no | sensor readings |
| `smartirrigation/{device_id}/status` | device → cloud | **yes** | online / offline, firmware, sensor health; also the Last-Will |
| `smartirrigation/{device_id}/commands` | cloud → device | no | pump, valve, emergency stop, configuration |
| `smartirrigation/{device_id}/ack` | device → cloud | no | result of each command |
| `smartirrigation/{device_id}/alerts` | device → cloud | no | protections that tripped, offline-mode events |

`{device_id}` is the identifier created at registration (`esp32-` + 8 hex digits). It is also
the MQTT username and client ID.

## Payloads

The examples are real output of the firmware's payload builder (`contract_tool emit`).

### telemetry

```json
{"v":1,"device_id":"esp32-c0ffee01","farm_id":"11111111-1111-1111-1111-111111111111",
 "zone_id":"22222222-2222-2222-2222-222222222222","ts":1794400000,"seq":12,
 "soil_moisture":37.4,"temperature":29.1,"humidity":61.0,"light":43210,"rain":false,
 "rain_level":2,"flow_lpm":0.00,"total_litres":88.50,"tank_level":72.0,"pump":false,
 "valve":false,"buffered":false,"sim":false}
```

| Field | Unit / meaning | Accepted range |
|---|---|---|
| `ts` | Unix seconds, UTC. `0` when the clock is not synchronised; the backend then uses the receive time | |
| `seq` | message counter since boot | ≥ 0 |
| `soil_moisture` | % of the calibrated dry–wet span | 0 – 100 |
| `temperature` | °C | −40 – 85 |
| `humidity` | % relative humidity | 0 – 100 |
| `light` | lux | 0 – 200 000 |
| `rain` / `rain_level` | rain detected / wetness of the plate in % | – / 0 – 100 |
| `flow_lpm` / `total_litres` | litres per minute / litres since boot | 0 – 200 / ≥ 0 |
| `tank_level` | % full | 0 – 100 |
| `pump`, `valve` | actuator states | |
| `buffered` | `true` for readings stored while offline and sent later | |
| `sim` | `true` only for simulated devices | |

A sensor that failed sends `null`. A value outside its range is stored as NULL and named in
`invalid_fields`; the message is still accepted. Unknown extra fields are ignored. A message
whose `device_id` does not match the topic, or which is not valid JSON, is rejected and counted.

### status

```json
{"device_id":"esp32-c0ffee01","state":"online","fw":"1.0.0","ip":"192.168.1.77","rssi":-67,
 "uptime_s":86400,"sensors":{"soil":"ok","dht":"fault","bh1750":"ok","rain":"ok","flow":"ok",
 "tank":"fault"},"mode":"offline_failsafe","estop":true,"pump":false,"ts":1794400000}
```

Published on connect, every 60 s and whenever something changes. `mode` is `cloud` or
`offline_failsafe`. The Last-Will registered with the broker is
`{"device_id":"…","state":"offline"}` (retained), so a controller that loses power is shown as
offline as soon as the broker notices.

### commands

```json
{"command_id":"6f1c1f0e-7f39-4f0b-9c0a-0d4c3b2a1f00","type":"pump_on","valve":0,
 "duration_s":120,"max_litres":16.0,"issued_at":1794400000,"expires_at":1794400120}
```

| `type` | Parameters | Effect |
|---|---|---|
| `pump_on` | `valve`, `duration_s`, `max_litres` | Open the valve, start the pump, stop at whichever limit comes first |
| `pump_off` | – | Stop the pump and close the valves (always accepted) |
| `valve_open` / `valve_close` | `valve` | Operate one valve without the pump |
| `emergency_stop` | – | Stop everything and latch; survives a reboot |
| `clear_emergency_stop` | – | Release the latch |
| `set_config` | `config` object | Update the limits stored on the controller: `max_duration_s`, `max_litres`, `min_tank_pct`, `moisture_min_pct`, `moisture_target_pct`, `min_interval_min` |

`set_config` is sent automatically when a device is assigned to a zone or the zone's limits
change. The firmware clamps every value to its compiled-in hard limits
(`HARD_MAX_DURATION_S` = 1800 s, `HARD_MAX_LITRES` = 500 L); the cloud cannot raise them.

### ack

```json
{"command_id":"6f1c…","device_id":"esp32-c0ffee01","status":"accepted","ts":1794400001}
{"command_id":"6f1c…","device_id":"esp32-c0ffee01","status":"completed","reason":"duration","litres":15.87,"duration_s":120,"ts":1794400121}
{"command_id":"6f1c…","device_id":"esp32-c0ffee01","status":"rejected","reason":"tank_low","ts":1794400001}
```

| `status` | Meaning |
|---|---|
| `accepted` | The command passed the local checks and is being executed |
| `completed` | The run ended normally; `reason` is `duration`, `volume` or `command` (stopped by the user) |
| `rejected` | Refused by the local rules: `estop`, `busy`, `invalid_duration`, `tank_low`, `expired`, `duplicate`, `unknown_command`, `invalid_valve` |
| `failed` | A protection aborted the run: `estop`, `tank_low`, `dry_run` |

### alerts

```json
{"device_id":"esp32-c0ffee01","code":"DRY_RUN","severity":"critical",
 "message":"Pump stopped: no water flow detected","value":0.00,"ts":1794400030}
```

| `code` | Raised when | Notification type | Sent by firmware 1.0 |
|---|---|---|---|
| `DRY_RUN` | Pump on but no flow for 10 s; the pump is stopped | pump malfunction | yes |
| `TANK_LOW` | Tank below the minimum (a running pump is stopped) | tank empty | yes |
| `LEAK` | Flow with the pump off for 30 s | abnormal flow | yes |
| `ESTOP` | Emergency stop pressed or commanded | emergency stop | yes |
| `LOCAL_IRRIGATION_START` / `_END` | Offline fail-safe run started / finished (with litres and duration) | irrigation started / completed | yes |
| `NO_FLOW`, `TANK_EMPTY`, `FLOW_ABNORMAL`, `SENSOR_FAULT`, `RAIN_STOP`, `MAX_DURATION`, `MAX_VOLUME`, `OFFLINE_MODE` | Understood by the backend and mapped to notifications | various | not yet – reserved for firmware extensions |

Any other code is stored as a generic "Device alert" notification. Sensor faults reach the
backend through the `sensors` object of the status message, and time / volume stops through
the `reason` of the final acknowledgement.

## Command life cycle

```
pending ──publish──▶ sent ──ack accepted──▶ accepted ──ack completed──▶ completed
                      │                        └──────ack failed──────▶ failed
                      ├──ack rejected──▶ rejected
                      └──no ack before expires_at──▶ expired
```

- The command row is committed to the database **before** it is published, so an
  acknowledgement can never arrive for a command the backend does not know.
- `expires_at` = `issued_at` + `COMMAND_TTL_S` (120 s). The firmware drops an expired command
  instead of running it late. It connects to the broker only after its clock has been
  synchronised by NTP (TLS certificate validation needs the time as well), so the expiry
  check always has a valid clock.
- The firmware remembers the last 16 command IDs and answers `duplicate` to a repeat.
- A `pump_on` that expires or is rejected closes its irrigation event and notifies the user.

## Quality of service

The backend subscribes and publishes commands with QoS 1; the ESP32 subscribes to its command
topic with QoS 1. The firmware uses the PubSubClient library, which can only *publish* with
QoS 0, so delivery from the device is protected at the application level instead:

- acknowledgements and alerts wait in an outbox and are re-sent until the publish succeeds;
- telemetry taken while offline is buffered (one reading per minute, 4 hours) and replayed
  with `"buffered": true`;
- every command is tracked by its `command_id` until an acknowledgement arrives or it expires.

A reading lost in transit is replaced by the next one 15 seconds later.

## Security

| Measure | Where |
|---|---|
| TLS 1.2 on port 8883, no plain-text listener | `mqtt/config/mosquitto.conf` |
| No anonymous clients | `allow_anonymous false` |
| One username and password per device (the device ID and its 256-bit secret) | broker password file, PBKDF2-SHA512 hashes |
| A device may publish only to its own `telemetry`, `status`, `ack`, `alerts` and read only its own `commands` | `mqtt/config/acl.conf`, pattern rules with `%u` |
| The backend account may read device topics and write only `commands` | `acl.conf` |
| The broker certificate is verified by the ESP32 and the backend against your CA | `MQTT_CA_CERT` |
| Message size limited to 16 kB | `max_packet_size` |

The integration tests (`tests/integration/test_mqtt_broker.py`) confirm against a real broker
that unauthenticated and unencrypted clients are refused, that telemetry published under
another device's ID is dropped, that a client subscribed to `smartirrigation/#` receives
nothing belonging to other devices, and that a device cannot inject commands.

## Setting up the broker

See `docs/INSTALLATION.md`, section D. In short:

```bash
mqtt/scripts/generate_certs.sh <broker-ip-or-name> localhost mosquitto
python mqtt/scripts/manage_devices.py add backend
python mqtt/scripts/manage_devices.py add esp32-xxxxxxxx     # or let the backend do it (MQTT_PASSWD_FILE)
python mqtt/scripts/manage_devices.py list
```

Mosquitto reloads the password file on `SIGHUP` (`docker compose kill -s HUP mosquitto`).

## Testing the cloud path without hardware

`tests/simulator/esp32_simulator.py` connects to the real broker exactly as the firmware does
(TLS, device credentials, Last-Will, command subscription) and behaves like a controller:

```bash
python tests/simulator/esp32_simulator.py --device-id esp32-3fa9c1d2 --secret <device secret> \
    --host localhost --port 8883 --ca mqtt/certs/ca.crt --zone-id <zone uuid> --farm-id <farm uuid>
```

Its messages carry `"sim": true`, so everything it produces is labelled as simulated.
