// MQTT payload builders and the command parser (the JSON contract shared with the backend,
// see docs/MQTT.md and backend/app/mqtt/payloads.py). Pure code, unit-tested on the host.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include "../core/Types.h"

namespace si {
namespace payloads {

struct Identity {
    const char* deviceId;
    const char* farmId;
    const char* zoneId;
};

struct SensorHealth {
    bool soil, dht, bh1750, rain, flow, tank;
};

/// smartirrigation/{id}/telemetry. Returns the payload length, 0 if the buffer is too small.
size_t buildTelemetry(char* buf, size_t cap, const Identity& id, const TelemetryRecord& rec, bool buffered);

/// smartirrigation/{id}/status (retained). `online=false` is the Last-Will payload.
size_t buildStatus(char* buf, size_t cap, const Identity& id, bool online, const char* firmware,
                   const char* ip, int rssi, uint32_t uptimeS, const SensorHealth& health,
                   bool offlineFailsafeMode, bool estop, bool pump, uint32_t epoch);

/// smartirrigation/{id}/ack. status: accepted | completed | rejected | failed.
/// litres < 0 / durationS < 0 = omit the field.
size_t buildAck(char* buf, size_t cap, const Identity& id, const char* commandId, const char* status,
                const char* reason, float litres, long durationS, uint32_t epoch);

/// smartirrigation/{id}/alerts. litres < 0 / durationS < 0 = omit; hasValue=false omits "value".
size_t buildAlert(char* buf, size_t cap, const Identity& id, const char* code, const char* severity,
                  const char* message, bool hasValue, float value, float litres, long durationS,
                  uint32_t epoch);

/// Parses a command payload. Returns false when the JSON is malformed or has no command_id / type.
bool parseCommand(const char* json, size_t len, Command* out);

CommandType commandTypeFromString(const char* name);

}  // namespace payloads
}  // namespace si
