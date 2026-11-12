// The same hard limits the firmware builds from include/config.h.
#pragma once
#include "../../firmware/include/config.h"
#include "../../firmware/src/safety/SafetyRules.h"

inline si::safety::HardLimits hardLimits() {
    si::safety::HardLimits h;
    h.maxDurationS = HARD_MAX_DURATION_S;
    h.maxLitres = HARD_MAX_LITRES;
    h.dryRunGraceMs = DRY_RUN_GRACE_MS;
    h.noFlowLpm = NO_FLOW_LPM;
    h.leakFlowLpm = LEAK_FLOW_LPM;
    h.leakConfirmMs = LEAK_CONFIRM_MS;
    h.offlineGraceMs = OFFLINE_GRACE_MS;
    h.failsafeDurationS = FAILSAFE_DURATION_S;
    h.failsafeCriticalFactor = FAILSAFE_CRITICAL_FACTOR;
    h.failsafeMinIntervalMs = FAILSAFE_MIN_INTERVAL_MS;
    h.minValidEpoch = MIN_VALID_EPOCH;
    return h;
}

inline si::Limits testLimits() {
    return si::safety::defaultLimits(DEFAULT_MAX_DURATION_S, DEFAULT_MAX_LITRES, DEFAULT_MIN_TANK_PCT,
                                     DEFAULT_MOISTURE_MIN_PCT, DEFAULT_MOISTURE_TARGET_PCT,
                                     DEFAULT_MIN_INTERVAL_MIN);
}
