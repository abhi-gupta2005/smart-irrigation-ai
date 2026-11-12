#include "SafetyRules.h"

#include <string.h>

namespace si {
namespace safety {

static float clampf(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
static uint32_t clampu(uint32_t v, uint32_t lo, uint32_t hi) { return v < lo ? lo : (v > hi ? hi : v); }

const char* toString(Reject r) {
    switch (r) {
        case Reject::Estop: return "estop";
        case Reject::Busy: return "busy";
        case Reject::InvalidDuration: return "invalid_duration";
        case Reject::TankLow: return "tank_low";
        case Reject::Expired: return "expired";
        case Reject::Duplicate: return "duplicate";
        case Reject::UnknownCommand: return "unknown_command";
        case Reject::InvalidValve: return "invalid_valve";
        default: return "";
    }
}

const char* toString(StopReason r) {
    switch (r) {
        case StopReason::Duration: return "duration";
        case StopReason::Volume: return "volume";
        case StopReason::Command: return "command";
        case StopReason::Estop: return "estop";
        case StopReason::TankLow: return "tank_low";
        case StopReason::DryRun: return "dry_run";
        default: return "";
    }
}

bool isSafetyStop(StopReason r) {
    return r == StopReason::Estop || r == StopReason::TankLow || r == StopReason::DryRun;
}

Limits defaultLimits(uint32_t maxDurationS, float maxLitres, float minTankPct, float moistureMinPct,
                     float moistureTargetPct, uint32_t minIntervalMin) {
    Limits l;
    l.maxDurationS = maxDurationS;
    l.maxLitres = maxLitres;
    l.minTankPct = minTankPct;
    l.moistureMinPct = moistureMinPct;
    l.moistureTargetPct = moistureTargetPct;
    l.minIntervalMin = minIntervalMin;
    return l;
}

Limits applyConfig(const Limits& current, const Command& cmd, const HardLimits& hard) {
    Limits out = current;
    if (cmd.configMask & CFG_MAX_DURATION) out.maxDurationS = clampu(cmd.config.maxDurationS, 10, hard.maxDurationS);
    if (cmd.configMask & CFG_MAX_LITRES) out.maxLitres = clampf(cmd.config.maxLitres, 1.0f, hard.maxLitres);
    if (cmd.configMask & CFG_MIN_TANK) out.minTankPct = clampf(cmd.config.minTankPct, 0.0f, 100.0f);
    if (cmd.configMask & CFG_MOISTURE_MIN) out.moistureMinPct = clampf(cmd.config.moistureMinPct, 0.0f, 100.0f);
    if (cmd.configMask & CFG_MOISTURE_TARGET)
        out.moistureTargetPct = clampf(cmd.config.moistureTargetPct, 0.0f, 100.0f);
    if (cmd.configMask & CFG_MIN_INTERVAL) out.minIntervalMin = clampu(cmd.config.minIntervalMin, 0, 10080);
    if (out.moistureMinPct >= out.moistureTargetPct) {  // keep the pair consistent
        out.moistureMinPct = current.moistureMinPct;
        out.moistureTargetPct = current.moistureTargetPct;
    }
    return out;
}

bool tankTooLow(const SensorSnapshot& s, const Limits& limits) {
    if (s.tankFloatLow) return true;                       // hardware float switch wins
    return s.tankValid && s.tankPct < limits.minTankPct;   // unknown level: dry-run protection covers it
}

bool isExpired(const Command& cmd, uint32_t nowEpoch, const HardLimits& hard) {
    if (cmd.expiresAt == 0 || nowEpoch < hard.minValidEpoch) return false;  // cannot judge without a clock
    return nowEpoch > cmd.expiresAt;
}

Reject validatePumpOn(const Command& cmd, const Inputs& in, const RunState& run, const Limits& limits,
                      const HardLimits& hard, uint8_t valveCount, uint32_t* durationS, float* maxLitres) {
    if (isExpired(cmd, in.nowEpoch, hard)) return Reject::Expired;
    if (in.estop) return Reject::Estop;
    if (run.active) return Reject::Busy;
    if (cmd.durationS == 0) return Reject::InvalidDuration;
    if (cmd.valve >= valveCount) return Reject::InvalidValve;
    if (tankTooLow(in.sensors, limits)) return Reject::TankLow;

    uint32_t d = cmd.durationS;
    if (d > limits.maxDurationS) d = limits.maxDurationS;
    if (d > hard.maxDurationS) d = hard.maxDurationS;
    float v = cmd.maxLitres > 0.0f ? cmd.maxLitres : limits.maxLitres;
    if (v > limits.maxLitres) v = limits.maxLitres;
    if (v > hard.maxLitres) v = hard.maxLitres;
    if (durationS) *durationS = d;
    if (maxLitres) *maxLitres = v;
    return Reject::None;
}

StopReason monitorRun(RunState& run, const Inputs& in, const Limits& limits, const HardLimits& hard) {
    if (!run.active) return StopReason::None;
    if (in.estop) return StopReason::Estop;
    if (tankTooLow(in.sensors, limits)) return StopReason::TankLow;

    // Dry-run protection: the pump must produce flow within the grace period, and keep it.
    if (in.sensors.flowLpm < hard.noFlowLpm) {
        if (run.noFlowSinceMs == 0) run.noFlowSinceMs = in.nowMs ? in.nowMs : 1;
        if (static_cast<uint32_t>(in.nowMs - run.noFlowSinceMs) >= hard.dryRunGraceMs) return StopReason::DryRun;
    } else {
        run.noFlowSinceMs = 0;
    }

    if (run.litres >= run.maxLitres) return StopReason::Volume;
    uint32_t elapsedMs = static_cast<uint32_t>(in.nowMs - run.startedMs);  // wrap-safe subtraction
    if (elapsedMs >= run.durationS * 1000UL) return StopReason::Duration;
    return StopReason::None;
}

bool leakDetected(bool pumpOn, float flowLpm, uint32_t nowMs, uint32_t* leakSinceMs, const HardLimits& hard) {
    if (pumpOn || flowLpm <= hard.leakFlowLpm) {
        *leakSinceMs = 0;
        return false;
    }
    if (*leakSinceMs == 0) *leakSinceMs = nowMs ? nowMs : 1;
    return static_cast<uint32_t>(nowMs - *leakSinceMs) >= hard.leakConfirmMs;
}

FailsafeDecision offlineFailsafe(const Inputs& in, const RunState& run, const Limits& limits,
                                 const HardLimits& hard, uint32_t offlineForMs,
                                 uint32_t msSinceLastIrrigation, bool everIrrigated) {
    FailsafeDecision no = {false, 0, 0.0f};
    if (offlineForMs < hard.offlineGraceMs) return no;       // the cloud may still come back
    if (run.active || in.estop) return no;
    const SensorSnapshot& s = in.sensors;
    if (!s.soilValid) return no;                               // never irrigate blind
    if (s.soilPct >= limits.moistureMinPct * hard.failsafeCriticalFactor) return no;
    if (s.rainValid && s.rain) return no;
    if (!s.tankValid && !s.tankFloatLow) return no;            // tank level must be KNOWN to be fine
    if (tankTooLow(s, limits)) return no;
    uint32_t minInterval = limits.minIntervalMin * 60000UL;
    if (minInterval < hard.failsafeMinIntervalMs) minInterval = hard.failsafeMinIntervalMs;
    if (everIrrigated && msSinceLastIrrigation < minInterval) return no;

    FailsafeDecision yes;
    yes.irrigate = true;
    yes.durationS = hard.failsafeDurationS < limits.maxDurationS ? hard.failsafeDurationS : limits.maxDurationS;
    yes.maxLitres = limits.maxLitres < hard.maxLitres ? limits.maxLitres : hard.maxLitres;
    return yes;
}

bool CommandDeduper::seenBefore(const char* id) {
    if (!id || !id[0]) return false;
    for (uint8_t i = 0; i < kSlots; ++i) {
        if (strncmp(ids_[i], id, sizeof(ids_[i])) == 0) return true;
    }
    strncpy(ids_[next_], id, sizeof(ids_[next_]) - 1);
    ids_[next_][sizeof(ids_[next_]) - 1] = '\0';
    next_ = static_cast<uint8_t>((next_ + 1) % kSlots);
    return false;
}

}  // namespace safety
}  // namespace si
