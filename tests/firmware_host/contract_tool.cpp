// Cross-language contract helper used by tests/integration/test_firmware_contract.py.
//
//   contract_tool emit            prints the payloads the firmware builds (one JSON document per line)
//   contract_tool parse < file    parses a command JSON with the firmware parser and prints the fields
//
// This lets the Python test-suite check that (a) every payload the firmware produces passes the
// backend's validation schemas and (b) every command the backend publishes is understood by the
// firmware parser – with the real code from both sides.
#include <cstdio>
#include <cstring>
#include <iostream>
#include <iterator>
#include <string>

#include "../../firmware/src/communication/Payloads.h"

using namespace si;

static const char* typeName(CommandType t) {
    switch (t) {
        case CommandType::PumpOn: return "pump_on";
        case CommandType::PumpOff: return "pump_off";
        case CommandType::ValveOpen: return "valve_open";
        case CommandType::ValveClose: return "valve_close";
        case CommandType::EmergencyStop: return "emergency_stop";
        case CommandType::ClearEmergencyStop: return "clear_emergency_stop";
        case CommandType::SetConfig: return "set_config";
        default: return "unknown";
    }
}

static int emit() {
    payloads::Identity id = {"esp32-c0ffee01", "11111111-1111-1111-1111-111111111111",
                             "22222222-2222-2222-2222-222222222222"};
    char buf[1024];
    TelemetryRecord rec;
    rec.epoch = 1794400000UL; rec.seq = 12;
    rec.sensors.soilPct = 37.4f; rec.sensors.soilValid = true;
    rec.sensors.temperatureC = 29.1f; rec.sensors.temperatureValid = true;
    rec.sensors.humidityPct = 61.0f; rec.sensors.humidityValid = true;
    rec.sensors.lightLux = 43210.0f; rec.sensors.lightValid = true;
    rec.sensors.rainValid = true; rec.sensors.rain = false; rec.sensors.rainLevelPct = 2.0f;
    rec.sensors.flowLpm = 0.0f; rec.sensors.totalLitres = 88.5f;
    rec.sensors.tankPct = 72.0f; rec.sensors.tankValid = true;
    payloads::buildTelemetry(buf, sizeof(buf), id, rec, false);
    std::printf("telemetry\t%s\n", buf);

    TelemetryRecord faulty = rec;                       // every sensor failed; replayed from the buffer
    faulty.seq = 13; faulty.epoch = 0;
    faulty.sensors.soilValid = faulty.sensors.temperatureValid = faulty.sensors.humidityValid = false;
    faulty.sensors.lightValid = faulty.sensors.rainValid = faulty.sensors.tankValid = false;
    payloads::buildTelemetry(buf, sizeof(buf), id, faulty, true);
    std::printf("telemetry\t%s\n", buf);

    payloads::SensorHealth health = {true, false, true, true, true, false};
    payloads::buildStatus(buf, sizeof(buf), id, true, "1.0.0", "192.168.1.77", -67, 86400, health, true, true,
                          false, 1794400000UL);
    std::printf("status\t%s\n", buf);
    payloads::buildStatus(buf, sizeof(buf), id, false, "", "", 0, 0, health, false, false, false, 0);
    std::printf("status\t%s\n", buf);

    const char* cmd = "6f1c1f0e-7f39-4f0b-9c0a-0d4c3b2a1f00";
    payloads::buildAck(buf, sizeof(buf), id, cmd, "accepted", nullptr, -1.0f, -1, 1794400001UL);
    std::printf("ack\t%s\n", buf);
    payloads::buildAck(buf, sizeof(buf), id, cmd, "completed", "duration", 15.87f, 120, 1794400121UL);
    std::printf("ack\t%s\n", buf);
    payloads::buildAck(buf, sizeof(buf), id, cmd, "rejected", "tank_low", -1.0f, -1, 1794400001UL);
    std::printf("ack\t%s\n", buf);

    payloads::buildAlert(buf, sizeof(buf), id, "DRY_RUN", "critical", "Pump stopped: no water flow detected",
                         true, 0.0f, -1.0f, -1, 1794400030UL);
    std::printf("alerts\t%s\n", buf);
    payloads::buildAlert(buf, sizeof(buf), id, "LOCAL_IRRIGATION_END", "info", "Offline fail-safe run finished",
                         false, 0.0f, 14.2f, 120, 1794400300UL);
    std::printf("alerts\t%s\n", buf);
    return 0;
}

static int parse() {
    std::string json((std::istreambuf_iterator<char>(std::cin)), std::istreambuf_iterator<char>());
    Command cmd;
    if (!payloads::parseCommand(json.c_str(), json.size(), &cmd)) {
        std::printf("{\"ok\":false}\n");
        return 0;
    }
    std::printf("{\"ok\":true,\"command_id\":\"%s\",\"type\":\"%s\",\"duration_s\":%lu,\"max_litres\":%.3f,"
                "\"valve\":%u,\"issued_at\":%lu,\"expires_at\":%lu,\"has_config\":%s,\"config_mask\":%u,"
                "\"cfg_max_duration_s\":%lu,\"cfg_max_litres\":%.3f,\"cfg_min_tank_pct\":%.3f,"
                "\"cfg_moisture_min_pct\":%.3f,\"cfg_moisture_target_pct\":%.3f,\"cfg_min_interval_min\":%lu}\n",
                cmd.id, typeName(cmd.type), static_cast<unsigned long>(cmd.durationS), cmd.maxLitres,
                static_cast<unsigned>(cmd.valve), static_cast<unsigned long>(cmd.issuedAt),
                static_cast<unsigned long>(cmd.expiresAt), cmd.hasConfig ? "true" : "false",
                static_cast<unsigned>(cmd.configMask), static_cast<unsigned long>(cmd.config.maxDurationS),
                cmd.config.maxLitres, cmd.config.minTankPct, cmd.config.moistureMinPct,
                cmd.config.moistureTargetPct, static_cast<unsigned long>(cmd.config.minIntervalMin));
    return 0;
}

int main(int argc, char** argv) {
    if (argc == 2 && std::strcmp(argv[1], "emit") == 0) return emit();
    if (argc == 2 && std::strcmp(argv[1], "parse") == 0) return parse();
    std::fprintf(stderr, "usage: contract_tool emit | parse < command.json\n");
    return 2;
}
