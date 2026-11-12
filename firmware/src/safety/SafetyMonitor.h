// Applies the pure rules in SafetyRules.h to the real pump and valves.
//
// The monitor is the ONLY code that switches the pump. It is driven by a dedicated FreeRTOS task
// (see main.cpp) every SAFETY_INTERVAL_MS, independent of Wi-Fi / MQTT, so a slow or blocked
// network connection can never delay a safety stop.
#pragma once
#include <Arduino.h>

#include "../actuators/Actuators.h"
#include "../core/Types.h"
#include "../storage/ConfigStore.h"
#include "../storage/ErrorLog.h"
#include "SafetyRules.h"

namespace si {

/// Outgoing notifications. Implementations must not block (main.cpp queues them for MQTT).
class Reporter {
public:
    virtual ~Reporter() {}
    virtual void ack(const char* commandId, const char* status, const char* reason, float litres,
                     long durationS) = 0;
    virtual void alert(const char* code, const char* severity, const char* message, bool hasValue,
                       float value, float litres, long durationS) = 0;
    virtual void statusChanged() = 0;
    virtual void logError(ErrorCode code, int32_t detail) = 0;
};

class SafetyMonitor {
public:
    SafetyMonitor(PumpController& pump, ValveController& valves, ConfigStore& config, Reporter& reporter);
    void begin();
    /// Validates and executes one command from the cloud.
    void handleCommand(const Command& cmd, safety::Inputs in);
    /// Periodic supervision. `offlineForMs` = time since the cloud was last reachable.
    void update(safety::Inputs in, uint32_t offlineForMs);

    bool estop() const { return estop_; }
    const RunState& run() const { return run_; }
    const Limits& limits() const { return limits_; }
    bool pumpOn() const { return pump_.isOn(); }
    bool valveOpen() const { return valves_.anyOpen(); }
    bool failsafeMode() const { return failsafeMode_; }
    static safety::HardLimits hardLimits();

private:
    void startRun(const safety::Inputs& in, bool cloud, const char* commandId, uint32_t durationS,
                  float maxLitres, uint8_t valve);
    void stopRun(safety::StopReason reason, const safety::Inputs& in);
    void latchEstop(const safety::Inputs& in, const char* message);
    bool estopButtonPressed();

    PumpController& pump_;
    ValveController& valves_;
    ConfigStore& config_;
    Reporter& reporter_;
    safety::HardLimits hard_;
    safety::CommandDeduper dedupe_;
    Limits limits_;
    RunState run_;
    bool estop_ = false;
    bool failsafeMode_ = false;
    float litresAtStart_ = 0;
    uint32_t pumpStartAtMs_ = 0;
    uint32_t lastIrrigationEndMs_ = 0;
    bool everIrrigated_ = false;
    uint32_t leakSinceMs_ = 0;
    bool leakReported_ = false;
    uint8_t buttonLowCount_ = 0;
};

}  // namespace si
