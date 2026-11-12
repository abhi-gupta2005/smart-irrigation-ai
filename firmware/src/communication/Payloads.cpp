#include "Payloads.h"

#include <string.h>

#include "../core/JsonCodec.h"

namespace si {
namespace payloads {

size_t buildTelemetry(char* buf, size_t cap, const Identity& id, const TelemetryRecord& rec, bool buffered) {
    const SensorSnapshot& s = rec.sensors;
    JsonWriter w(buf, cap);
    w.beginObject();
    w.addInt("v", 1);
    w.addString("device_id", id.deviceId);
    w.addString("farm_id", id.farmId);
    w.addString("zone_id", id.zoneId);
    w.addInt("ts", rec.epoch);
    w.addInt("seq", rec.seq);
    w.addNumberOrNull("soil_moisture", s.soilPct, s.soilValid, 1);
    w.addNumberOrNull("temperature", s.temperatureC, s.temperatureValid, 1);
    w.addNumberOrNull("humidity", s.humidityPct, s.humidityValid, 1);
    w.addNumberOrNull("light", s.lightLux, s.lightValid, 0);
    if (s.rainValid) w.addBool("rain", s.rain); else w.addNull("rain");
    w.addNumberOrNull("rain_level", s.rainLevelPct, s.rainValid, 0);
    w.addNumberOrNull("flow_lpm", s.flowLpm, s.flowValid, 2);
    w.addNumber("total_litres", s.totalLitres, 2);
    w.addNumberOrNull("tank_level", s.tankPct, s.tankValid, 1);
    w.addBool("pump", rec.pump);
    w.addBool("valve", rec.valve);
    w.addBool("buffered", buffered);
    w.addBool("sim", false);
    w.endObject();
    return w.ok() ? w.length() : 0;
}

size_t buildStatus(char* buf, size_t cap, const Identity& id, bool online, const char* firmware,
                   const char* ip, int rssi, uint32_t uptimeS, const SensorHealth& health,
                   bool offlineFailsafeMode, bool estop, bool pump, uint32_t epoch) {
    JsonWriter w(buf, cap);
    w.beginObject();
    w.addString("device_id", id.deviceId);
    w.addString("state", online ? "online" : "offline");
    if (online) {
        w.addString("fw", firmware);
        w.addString("ip", ip);
        w.addInt("rssi", rssi);
        w.addInt("uptime_s", uptimeS);
        w.beginObject("sensors");
        w.addString("soil", health.soil ? "ok" : "fault");
        w.addString("dht", health.dht ? "ok" : "fault");
        w.addString("bh1750", health.bh1750 ? "ok" : "fault");
        w.addString("rain", health.rain ? "ok" : "fault");
        w.addString("flow", health.flow ? "ok" : "fault");
        w.addString("tank", health.tank ? "ok" : "fault");
        w.endObject();
        w.addString("mode", offlineFailsafeMode ? "offline_failsafe" : "cloud");
        w.addBool("estop", estop);
        w.addBool("pump", pump);
        w.addInt("ts", epoch);
    }
    w.endObject();
    return w.ok() ? w.length() : 0;
}

size_t buildAck(char* buf, size_t cap, const Identity& id, const char* commandId, const char* status,
                const char* reason, float litres, long durationS, uint32_t epoch) {
    JsonWriter w(buf, cap);
    w.beginObject();
    w.addString("command_id", commandId);
    w.addString("device_id", id.deviceId);
    w.addString("status", status);
    if (reason && reason[0]) w.addString("reason", reason);
    if (litres >= 0.0f) w.addNumber("litres", litres, 2);
    if (durationS >= 0) w.addInt("duration_s", durationS);
    w.addInt("ts", epoch);
    w.endObject();
    return w.ok() ? w.length() : 0;
}

size_t buildAlert(char* buf, size_t cap, const Identity& id, const char* code, const char* severity,
                  const char* message, bool hasValue, float value, float litres, long durationS,
                  uint32_t epoch) {
    JsonWriter w(buf, cap);
    w.beginObject();
    w.addString("device_id", id.deviceId);
    w.addString("code", code);
    w.addString("severity", severity);
    w.addString("message", message);
    if (hasValue) w.addNumber("value", value, 2);
    if (litres >= 0.0f) w.addNumber("litres", litres, 2);
    if (durationS >= 0) w.addInt("duration_s", durationS);
    w.addInt("ts", epoch);
    w.endObject();
    return w.ok() ? w.length() : 0;
}

CommandType commandTypeFromString(const char* name) {
    if (!name) return CommandType::Unknown;
    if (strcmp(name, "pump_on") == 0) return CommandType::PumpOn;
    if (strcmp(name, "pump_off") == 0) return CommandType::PumpOff;
    if (strcmp(name, "valve_open") == 0) return CommandType::ValveOpen;
    if (strcmp(name, "valve_close") == 0) return CommandType::ValveClose;
    if (strcmp(name, "emergency_stop") == 0) return CommandType::EmergencyStop;
    if (strcmp(name, "clear_emergency_stop") == 0) return CommandType::ClearEmergencyStop;
    if (strcmp(name, "set_config") == 0) return CommandType::SetConfig;
    return CommandType::Unknown;
}

static bool positive(double v, double max) { return v >= 0.0 && v <= max; }

bool parseCommand(const char* json, size_t len, Command* out) {
    if (!out || !jsonIsObject(json, len)) return false;
    Command cmd;
    char type[32];
    if (!jsonGetString(json, len, "command_id", cmd.id, sizeof(cmd.id)) || cmd.id[0] == '\0') return false;
    if (!jsonGetString(json, len, "type", type, sizeof(type))) return false;
    cmd.type = commandTypeFromString(type);

    double number;
    if (jsonGetNumber(json, len, "duration_s", &number) && positive(number, 86400.0))
        cmd.durationS = static_cast<uint32_t>(number);
    if (jsonGetNumber(json, len, "max_litres", &number) && positive(number, 1e6))
        cmd.maxLitres = static_cast<float>(number);
    if (jsonGetNumber(json, len, "valve", &number) && positive(number, 255.0))
        cmd.valve = static_cast<uint8_t>(number);
    if (jsonGetNumber(json, len, "issued_at", &number) && positive(number, 4294967295.0))
        cmd.issuedAt = static_cast<uint32_t>(number);
    if (jsonGetNumber(json, len, "expires_at", &number) && positive(number, 4294967295.0))
        cmd.expiresAt = static_cast<uint32_t>(number);

    JsonSpan config = jsonFind(json, len, "config");
    if (config.found() && config.length > 1 && config.start[0] == '{') {
        cmd.hasConfig = true;
        const char* c = config.start;
        size_t n = config.length;
        if (jsonGetNumber(c, n, "max_duration_s", &number) && positive(number, 86400.0)) {
            cmd.config.maxDurationS = static_cast<uint32_t>(number); cmd.configMask |= CFG_MAX_DURATION;
        }
        if (jsonGetNumber(c, n, "max_litres", &number) && positive(number, 1e6)) {
            cmd.config.maxLitres = static_cast<float>(number); cmd.configMask |= CFG_MAX_LITRES;
        }
        if (jsonGetNumber(c, n, "min_tank_pct", &number) && positive(number, 100.0)) {
            cmd.config.minTankPct = static_cast<float>(number); cmd.configMask |= CFG_MIN_TANK;
        }
        if (jsonGetNumber(c, n, "moisture_min_pct", &number) && positive(number, 100.0)) {
            cmd.config.moistureMinPct = static_cast<float>(number); cmd.configMask |= CFG_MOISTURE_MIN;
        }
        if (jsonGetNumber(c, n, "moisture_target_pct", &number) && positive(number, 100.0)) {
            cmd.config.moistureTargetPct = static_cast<float>(number); cmd.configMask |= CFG_MOISTURE_TARGET;
        }
        if (jsonGetNumber(c, n, "min_interval_min", &number) && positive(number, 10080.0)) {
            cmd.config.minIntervalMin = static_cast<uint32_t>(number); cmd.configMask |= CFG_MIN_INTERVAL;
        }
    }
    *out = cmd;
    return true;
}

}  // namespace payloads
}  // namespace si
