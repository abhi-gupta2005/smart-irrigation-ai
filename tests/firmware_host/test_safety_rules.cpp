// Host-side unit tests of the controller's local safety rules.
#include <cstring>

#include "check.h"
#include "hard_limits.h"

using namespace si;
using namespace si::safety;

static Inputs healthy(uint32_t nowMs = 100000) {
    Inputs in;
    in.sensors.soilPct = 25; in.sensors.soilValid = true;
    in.sensors.tankPct = 80; in.sensors.tankValid = true;
    in.sensors.flowLpm = 0;
    in.sensors.rainValid = true; in.sensors.rain = false;
    in.nowMs = nowMs;
    in.nowEpoch = 1794400000UL;
    return in;
}

static Command pumpOn(uint32_t duration = 120, float litres = 20.0f) {
    Command c;
    std::strcpy(c.id, "6f1c1f0e-7f39-4f0b-9c0a-0d4c3b2a1f00");
    c.type = CommandType::PumpOn;
    c.durationS = duration;
    c.maxLitres = litres;
    c.issuedAt = 1794400000UL;
    c.expiresAt = 1794400120UL;
    return c;
}

static void test_pump_on_accepted_and_clamped() {
    HardLimits hard = hardLimits();
    Limits limits = testLimits();
    RunState run;
    uint32_t d = 0; float v = 0;
    CHECK(validatePumpOn(pumpOn(), healthy(), run, limits, hard, 2, &d, &v) == Reject::None);
    CHECK(d == 120); CHECK_NEAR(v, 20.0, 1e-6);

    // The cloud cannot exceed the configured limits ...
    CHECK(validatePumpOn(pumpOn(99999, 99999.0f), healthy(), run, limits, hard, 2, &d, &v) == Reject::None);
    CHECK(d == limits.maxDurationS); CHECK_NEAR(v, limits.maxLitres, 1e-6);
    // ... and configured limits cannot exceed the compile-time hard limits.
    Limits loose = limits; loose.maxDurationS = 999999; loose.maxLitres = 999999.0f;
    CHECK(validatePumpOn(pumpOn(99999, 99999.0f), healthy(), run, loose, hard, 2, &d, &v) == Reject::None);
    CHECK(d == HARD_MAX_DURATION_S); CHECK_NEAR(v, HARD_MAX_LITRES, 1e-6);
    // No volume in the command: the configured maximum applies.
    CHECK(validatePumpOn(pumpOn(60, 0.0f), healthy(), run, limits, hard, 2, &d, &v) == Reject::None);
    CHECK_NEAR(v, limits.maxLitres, 1e-6);
}

static void test_pump_on_rejections() {
    HardLimits hard = hardLimits();
    Limits limits = testLimits();
    RunState idle;
    uint32_t d; float v;

    Inputs estop = healthy(); estop.estop = true;
    CHECK(validatePumpOn(pumpOn(), estop, idle, limits, hard, 2, &d, &v) == Reject::Estop);

    RunState busy; busy.active = true;
    CHECK(validatePumpOn(pumpOn(), healthy(), busy, limits, hard, 2, &d, &v) == Reject::Busy);

    CHECK(validatePumpOn(pumpOn(0), healthy(), idle, limits, hard, 2, &d, &v) == Reject::InvalidDuration);

    Command badValve = pumpOn(); badValve.valve = 5;
    CHECK(validatePumpOn(badValve, healthy(), idle, limits, hard, 2, &d, &v) == Reject::InvalidValve);

    Inputs lowTank = healthy(); lowTank.sensors.tankPct = 10;
    CHECK(validatePumpOn(pumpOn(), lowTank, idle, limits, hard, 2, &d, &v) == Reject::TankLow);

    Inputs floatLow = healthy(); floatLow.sensors.tankFloatLow = true;   // float switch beats the level sensor
    CHECK(validatePumpOn(pumpOn(), floatLow, idle, limits, hard, 2, &d, &v) == Reject::TankLow);

    Inputs unknownTank = healthy(); unknownTank.sensors.tankValid = false;  // dry-run protection covers it
    CHECK(validatePumpOn(pumpOn(), unknownTank, idle, limits, hard, 2, &d, &v) == Reject::None);

    Inputs late = healthy(); late.nowEpoch = 1794400121UL;
    CHECK(validatePumpOn(pumpOn(), late, idle, limits, hard, 2, &d, &v) == Reject::Expired);
    Inputs noClock = healthy(); noClock.nowEpoch = 0;                  // cannot judge expiry without a clock
    CHECK(validatePumpOn(pumpOn(), noClock, idle, limits, hard, 2, &d, &v) == Reject::None);

    // Emergency stop has priority over every other reason.
    Inputs both = lowTank; both.estop = true;
    CHECK(validatePumpOn(pumpOn(), both, idle, limits, hard, 2, &d, &v) == Reject::Estop);
}

static RunState running(uint32_t startedMs, uint32_t durationS = 60, float maxLitres = 10.0f) {
    RunState run;
    run.active = true; run.cloudCommand = true;
    run.startedMs = startedMs; run.durationS = durationS; run.maxLitres = maxLitres;
    return run;
}

static void test_run_monitor_normal_stops() {
    HardLimits hard = hardLimits();
    Limits limits = testLimits();
    RunState run = running(100000);
    Inputs in = healthy(100000 + 30000); in.sensors.flowLpm = 8.0f;
    run.litres = 4.0f;
    CHECK(monitorRun(run, in, limits, hard) == StopReason::None);
    in.nowMs = 100000 + 60000;
    CHECK(monitorRun(run, in, limits, hard) == StopReason::Duration);
    in.nowMs = 100000 + 30000; run.litres = 10.0f;
    CHECK(monitorRun(run, in, limits, hard) == StopReason::Volume);
    RunState idle;
    CHECK(monitorRun(idle, in, limits, hard) == StopReason::None);
}

static void test_run_monitor_protections() {
    HardLimits hard = hardLimits();
    Limits limits = testLimits();

    // Dry run: no flow for DRY_RUN_GRACE_MS stops the pump; flow coming back resets the timer.
    RunState run = running(100000, 300, 100.0f);
    Inputs in = healthy(101000); in.sensors.flowLpm = 0.0f;
    CHECK(monitorRun(run, in, limits, hard) == StopReason::None);
    CHECK(run.noFlowSinceMs == 101000);
    in.nowMs = 101000 + DRY_RUN_GRACE_MS - 1;
    CHECK(monitorRun(run, in, limits, hard) == StopReason::None);
    in.sensors.flowLpm = 7.5f;
    CHECK(monitorRun(run, in, limits, hard) == StopReason::None);
    CHECK(run.noFlowSinceMs == 0);
    in.sensors.flowLpm = 0.1f; in.nowMs = 150000;
    CHECK(monitorRun(run, in, limits, hard) == StopReason::None);
    in.nowMs = 150000 + DRY_RUN_GRACE_MS;
    CHECK(monitorRun(run, in, limits, hard) == StopReason::DryRun);

    // Tank dropping below the minimum while running.
    RunState run2 = running(100000, 300, 100.0f);
    Inputs low = healthy(105000); low.sensors.flowLpm = 8.0f; low.sensors.tankPct = 14.0f;
    CHECK(monitorRun(run2, low, limits, hard) == StopReason::TankLow);

    // Emergency stop beats everything.
    low.estop = true;
    CHECK(monitorRun(run2, low, limits, hard) == StopReason::Estop);
    CHECK(isSafetyStop(StopReason::Estop) && isSafetyStop(StopReason::TankLow) && isSafetyStop(StopReason::DryRun));
    CHECK(!isSafetyStop(StopReason::Duration) && !isSafetyStop(StopReason::Volume) && !isSafetyStop(StopReason::Command));
}

static void test_millis_wraparound() {
    HardLimits hard = hardLimits();
    Limits limits = testLimits();
    RunState run = running(0xFFFFFFF0UL, 60, 100.0f);    // started just before millis() wraps (49.7 days)
    Inputs in = healthy(0x00000100UL); in.sensors.flowLpm = 8.0f;
    CHECK(monitorRun(run, in, limits, hard) == StopReason::None);   // only ~0.3 s elapsed
    in.nowMs = static_cast<uint32_t>(0xFFFFFFF0UL + 60000UL);       // wraps around
    CHECK(monitorRun(run, in, limits, hard) == StopReason::Duration);
}

static void test_leak_detection() {
    HardLimits hard = hardLimits();
    uint32_t since = 0;
    CHECK(!leakDetected(false, 0.0f, 1000, &since, hard));
    CHECK(!leakDetected(false, 2.0f, 2000, &since, hard));
    CHECK(since == 2000);
    CHECK(!leakDetected(false, 2.0f, 2000 + LEAK_CONFIRM_MS - 1, &since, hard));
    CHECK(leakDetected(false, 2.0f, 2000 + LEAK_CONFIRM_MS, &since, hard));
    CHECK(!leakDetected(true, 8.0f, 90000, &since, hard));          // flow with the pump on is expected
    CHECK(since == 0);
}

static void test_config_is_clamped() {
    HardLimits hard = hardLimits();
    Limits limits = testLimits();
    Command cmd; cmd.type = CommandType::SetConfig; cmd.hasConfig = true;
    cmd.config.maxDurationS = 999999; cmd.config.maxLitres = 1e6f; cmd.config.minTankPct = 250.0f;
    cmd.configMask = CFG_MAX_DURATION | CFG_MAX_LITRES | CFG_MIN_TANK;
    Limits out = applyConfig(limits, cmd, hard);
    CHECK(out.maxDurationS == HARD_MAX_DURATION_S);
    CHECK_NEAR(out.maxLitres, HARD_MAX_LITRES, 1e-6);
    CHECK_NEAR(out.minTankPct, 100.0, 1e-6);
    CHECK_NEAR(out.moistureMinPct, limits.moistureMinPct, 1e-6);    // untouched fields keep their value

    Command tiny; tiny.config.maxDurationS = 0; tiny.config.maxLitres = 0.0f;
    tiny.configMask = CFG_MAX_DURATION | CFG_MAX_LITRES;
    Limits floor = applyConfig(limits, tiny, hard);
    CHECK(floor.maxDurationS == 10); CHECK_NEAR(floor.maxLitres, 1.0, 1e-6);

    Command inverted; inverted.config.moistureMinPct = 70; inverted.config.moistureTargetPct = 40;
    inverted.configMask = CFG_MOISTURE_MIN | CFG_MOISTURE_TARGET;
    Limits kept = applyConfig(limits, inverted, hard);              // inconsistent pair is ignored
    CHECK_NEAR(kept.moistureMinPct, limits.moistureMinPct, 1e-6);
    CHECK_NEAR(kept.moistureTargetPct, limits.moistureTargetPct, 1e-6);
}

static void test_offline_failsafe() {
    HardLimits hard = hardLimits();
    Limits limits = testLimits();   // minimum moisture 30 % -> critical below 24 %
    RunState idle;
    Inputs dry = healthy(); dry.sensors.soilPct = 18;

    FailsafeDecision d = offlineFailsafe(dry, idle, limits, hard, OFFLINE_GRACE_MS, 0, false);
    CHECK(d.irrigate); CHECK(d.durationS == FAILSAFE_DURATION_S); CHECK_NEAR(d.maxLitres, limits.maxLitres, 1e-6);

    CHECK(!offlineFailsafe(dry, idle, limits, hard, OFFLINE_GRACE_MS - 1, 0, false).irrigate);  // cloud may return
    Inputs moist = dry; moist.sensors.soilPct = 26;                                             // dry but not critical
    CHECK(!offlineFailsafe(moist, idle, limits, hard, OFFLINE_GRACE_MS, 0, false).irrigate);
    Inputs blind = dry; blind.sensors.soilValid = false;                                        // never irrigate blind
    CHECK(!offlineFailsafe(blind, idle, limits, hard, OFFLINE_GRACE_MS, 0, false).irrigate);
    Inputs raining = dry; raining.sensors.rain = true;
    CHECK(!offlineFailsafe(raining, idle, limits, hard, OFFLINE_GRACE_MS, 0, false).irrigate);
    Inputs lowTank = dry; lowTank.sensors.tankPct = 5;
    CHECK(!offlineFailsafe(lowTank, idle, limits, hard, OFFLINE_GRACE_MS, 0, false).irrigate);
    Inputs unknownTank = dry; unknownTank.sensors.tankValid = false;                            // must be KNOWN ok
    CHECK(!offlineFailsafe(unknownTank, idle, limits, hard, OFFLINE_GRACE_MS, 0, false).irrigate);
    Inputs stopped = dry; stopped.estop = true;
    CHECK(!offlineFailsafe(stopped, idle, limits, hard, OFFLINE_GRACE_MS, 0, false).irrigate);
    RunState busy; busy.active = true;
    CHECK(!offlineFailsafe(dry, busy, limits, hard, OFFLINE_GRACE_MS, 0, false).irrigate);
    // At most one fail-safe run per interval.
    CHECK(!offlineFailsafe(dry, idle, limits, hard, OFFLINE_GRACE_MS, FAILSAFE_MIN_INTERVAL_MS - 1, true).irrigate);
    CHECK(offlineFailsafe(dry, idle, limits, hard, OFFLINE_GRACE_MS, FAILSAFE_MIN_INTERVAL_MS, true).irrigate);
    Limits shortRuns = limits; shortRuns.maxDurationS = 45;
    CHECK(offlineFailsafe(dry, idle, shortRuns, hard, OFFLINE_GRACE_MS, 0, false).durationS == 45);
}

static void test_command_deduplication_and_strings() {
    CommandDeduper dedupe;
    CHECK(!dedupe.seenBefore("a")); CHECK(dedupe.seenBefore("a")); CHECK(!dedupe.seenBefore("b"));
    char id[16];
    for (int i = 0; i < 16; ++i) { std::snprintf(id, sizeof(id), "c%d", i); CHECK(!dedupe.seenBefore(id)); }
    CHECK(!dedupe.seenBefore("a"));       // "a" has aged out of the 16-entry window
    CHECK(dedupe.seenBefore("c15"));
    CHECK(!dedupe.seenBefore(""));        // empty ids are never treated as duplicates

    CHECK_STR(toString(Reject::TankLow), "tank_low"); CHECK_STR(toString(Reject::Estop), "estop");
    CHECK_STR(toString(Reject::Expired), "expired"); CHECK_STR(toString(Reject::Busy), "busy");
    CHECK_STR(toString(StopReason::DryRun), "dry_run"); CHECK_STR(toString(StopReason::Duration), "duration");
    CHECK_STR(toString(StopReason::Volume), "volume"); CHECK_STR(toString(StopReason::Command), "command");
}

int main() {
    RUN(test_pump_on_accepted_and_clamped);
    RUN(test_pump_on_rejections);
    RUN(test_run_monitor_normal_stops);
    RUN(test_run_monitor_protections);
    RUN(test_millis_wraparound);
    RUN(test_leak_detection);
    RUN(test_config_is_clamped);
    RUN(test_offline_failsafe);
    RUN(test_command_deduplication_and_strings);
    return summary("safety_rules");
}
