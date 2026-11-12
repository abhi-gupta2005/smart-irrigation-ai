// Shared plain-data types. No Arduino dependency: also compiled by the host-side unit tests.
#pragma once
#include <stdint.h>

namespace si {

/// One consistent set of calibrated sensor values. A value is only meaningful when its
/// "...Valid" flag is true; invalid values are published as JSON null.
struct SensorSnapshot {
    float soilPct = 0;        bool soilValid = false;
    float temperatureC = 0;   bool temperatureValid = false;
    float humidityPct = 0;    bool humidityValid = false;
    float lightLux = 0;       bool lightValid = false;
    float rainLevelPct = 0;   bool rainValid = false;   bool rain = false;
    float flowLpm = 0;        bool flowValid = true;    // pulse counter: 0 L/min is a valid value
    float totalLitres = 0;
    float tankPct = 0;        bool tankValid = false;
    bool tankFloatLow = false;                            // optional float switch: true = empty
    uint32_t sampledAtMs = 0;
};

/// Limits that the cloud may adjust (set_config). Always clamped to the hard limits in config.h.
struct Limits {
    uint32_t maxDurationS;
    float maxLitres;
    float minTankPct;
    float moistureMinPct;
    float moistureTargetPct;
    uint32_t minIntervalMin;
};

enum class CommandType : uint8_t {
    Unknown, PumpOn, PumpOff, ValveOpen, ValveClose, EmergencyStop, ClearEmergencyStop, SetConfig
};

struct Command {
    char id[40] = {0};            // UUID string
    CommandType type = CommandType::Unknown;
    uint32_t durationS = 0;
    float maxLitres = 0;
    uint8_t valve = 0;
    uint32_t issuedAt = 0;        // unix seconds
    uint32_t expiresAt = 0;       // unix seconds, 0 = not given
    bool hasConfig = false;
    Limits config = {0, 0, 0, 0, 0, 0};
    uint8_t configMask = 0;       // bit i set = field i of `config` was present
};

enum ConfigField : uint8_t {
    CFG_MAX_DURATION = 1 << 0, CFG_MAX_LITRES = 1 << 1, CFG_MIN_TANK = 1 << 2,
    CFG_MOISTURE_MIN = 1 << 3, CFG_MOISTURE_TARGET = 1 << 4, CFG_MIN_INTERVAL = 1 << 5
};

/// State of the irrigation run in progress.
struct RunState {
    bool active = false;
    bool cloudCommand = false;    // false = started by the offline fail-safe rule
    char commandId[40] = {0};
    uint32_t startedMs = 0;
    uint32_t durationS = 0;
    float maxLitres = 0;
    float litres = 0;             // delivered so far (flow sensor)
    uint32_t noFlowSinceMs = 0;   // 0 = flow present
    uint8_t valve = 0;
};

/// Compact telemetry record for the offline buffer.
struct TelemetryRecord {
    uint32_t epoch = 0;           // 0 when the clock was not synced
    uint32_t seq = 0;
    SensorSnapshot sensors;
    bool pump = false;
    bool valve = false;
};

}  // namespace si
