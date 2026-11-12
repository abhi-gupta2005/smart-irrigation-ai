// Local safety rules of the controller – pure decision logic, no hardware access.
//
// These rules run on the ESP32 itself and do not depend on the cloud:
//   * every pump command is validated here before it is executed, whatever the cloud decided
//   * a running pump is supervised (time, volume, tank level, dry-run, emergency stop)
//   * cloud-supplied limits are clamped to the compile-time hard limits
//   * when the cloud is unreachable a conservative fail-safe rule may irrigate
// Unit-tested on the host: tests/firmware_host/test_safety_rules.cpp
#pragma once
#include <stdint.h>

#include "../core/Types.h"

namespace si {
namespace safety {

struct HardLimits {
    uint32_t maxDurationS;
    float maxLitres;
    uint32_t dryRunGraceMs;
    float noFlowLpm;
    float leakFlowLpm;
    uint32_t leakConfirmMs;
    uint32_t offlineGraceMs;
    uint32_t failsafeDurationS;
    float failsafeCriticalFactor;
    uint32_t failsafeMinIntervalMs;
    uint32_t minValidEpoch;
};

enum class Reject : uint8_t {
    None, Estop, Busy, InvalidDuration, TankLow, Expired, Duplicate, UnknownCommand, InvalidValve
};

enum class StopReason : uint8_t { None, Duration, Volume, Command, Estop, TankLow, DryRun };

/// What the safety rules need to know about the present moment.
struct Inputs {
    SensorSnapshot sensors;
    bool estop = false;        // latched emergency stop (button or command)
    uint32_t nowMs = 0;        // monotonic milliseconds
    uint32_t nowEpoch = 0;     // unix seconds; below minValidEpoch = clock not synced
};

const char* toString(Reject r);        // strings match the backend ("tank_low", "estop", ...)
const char* toString(StopReason r);
/// True for stops caused by a protection (reported as an aborted run).
bool isSafetyStop(StopReason r);

/// Default limits from compile-time constants.
Limits defaultLimits(uint32_t maxDurationS, float maxLitres, float minTankPct, float moistureMinPct,
                     float moistureTargetPct, uint32_t minIntervalMin);

/// Applies the fields present in `cmd` to `current`, clamped to sane ranges and the hard limits.
Limits applyConfig(const Limits& current, const Command& cmd, const HardLimits& hard);

/// True when the tank is known to be too low to run the pump.
bool tankTooLow(const SensorSnapshot& s, const Limits& limits);

/// Validates a pump_on command. On success fills the effective (clamped) duration and volume.
Reject validatePumpOn(const Command& cmd, const Inputs& in, const RunState& run, const Limits& limits,
                      const HardLimits& hard, uint8_t valveCount, uint32_t* durationS, float* maxLitres);

/// Expiry check shared by all command types (only possible with a synced clock).
bool isExpired(const Command& cmd, uint32_t nowEpoch, const HardLimits& hard);

/// Supervises a running pump. Updates run.noFlowSinceMs. Returns the reason to stop, or None.
StopReason monitorRun(RunState& run, const Inputs& in, const Limits& limits, const HardLimits& hard);

/// Flow with the pump off: returns true once it has persisted for leakConfirmMs.
bool leakDetected(bool pumpOn, float flowLpm, uint32_t nowMs, uint32_t* leakSinceMs, const HardLimits& hard);

struct FailsafeDecision {
    bool irrigate;
    uint32_t durationS;
    float maxLitres;
};

/// Offline fail-safe: irrigate briefly only when the soil is critically dry, everything needed
/// is known to be safe, and the cloud has been unreachable for a while.
FailsafeDecision offlineFailsafe(const Inputs& in, const RunState& run, const Limits& limits,
                                 const HardLimits& hard, uint32_t offlineForMs,
                                 uint32_t msSinceLastIrrigation, bool everIrrigated);

/// Remembers the most recent command ids so a redelivered command is not executed twice.
class CommandDeduper {
public:
    /// Returns true if the id was already seen; otherwise records it and returns false.
    bool seenBefore(const char* id);

private:
    static const uint8_t kSlots = 16;
    char ids_[kSlots][40] = {{0}};
    uint8_t next_ = 0;
};

}  // namespace safety
}  // namespace si
