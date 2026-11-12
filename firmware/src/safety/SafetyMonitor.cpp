#include "SafetyMonitor.h"

#include "config.h"

namespace si {

using namespace safety;

SafetyMonitor::SafetyMonitor(PumpController& pump, ValveController& valves, ConfigStore& config,
                             Reporter& reporter)
    : pump_(pump), valves_(valves), config_(config), reporter_(reporter), hard_(hardLimits()) {}

HardLimits SafetyMonitor::hardLimits() {
    HardLimits h;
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

void SafetyMonitor::begin() {
    pinMode(PIN_ESTOP_BUTTON, INPUT_PULLUP);
    limits_ = config_.loadLimits();
    estop_ = config_.loadEstop();  // an emergency stop survives a reset or power cut
    pump_.off();
    valves_.closeAll();
}

bool SafetyMonitor::estopButtonPressed() {
    // Debounce: the button must read LOW on two consecutive supervision cycles.
    if (digitalRead(PIN_ESTOP_BUTTON) == LOW) {
        if (buttonLowCount_ < 2) ++buttonLowCount_;
    } else {
        buttonLowCount_ = 0;
    }
    return buttonLowCount_ >= 2;
}

void SafetyMonitor::latchEstop(const Inputs& in, const char* message) {
    bool wasLatched = estop_;
    estop_ = true;
    if (run_.active) {
        Inputs stopped = in;
        stopped.estop = true;
        stopRun(StopReason::Estop, stopped);
    }
    pump_.off();
    valves_.closeAll();
    if (!wasLatched) {
        config_.saveEstop(true);
        reporter_.logError(ErrorCode::EstopSet, 0);
        reporter_.alert("ESTOP", "critical", message, false, 0.0f, -1.0f, -1);
        reporter_.statusChanged();
    }
}

void SafetyMonitor::startRun(const Inputs& in, bool cloud, const char* commandId, uint32_t durationS,
                             float maxLitres, uint8_t valve) {
    run_ = RunState();
    run_.active = true;
    run_.cloudCommand = cloud;
    if (commandId) strncpy(run_.commandId, commandId, sizeof(run_.commandId) - 1);
    run_.startedMs = in.nowMs;
    run_.durationS = durationS;
    run_.maxLitres = maxLitres;
    run_.valve = valve;
    litresAtStart_ = in.sensors.totalLitres;
    valves_.open(valve);                          // valve first, pump after VALVE_LEAD_MS (in update)
    pumpStartAtMs_ = in.nowMs + VALVE_LEAD_MS;
    reporter_.statusChanged();
}

void SafetyMonitor::stopRun(StopReason reason, const Inputs& in) {
    pump_.off();                                  // pump first, then the valve
    valves_.closeAll();
    if (!run_.active) return;
    long duration = static_cast<long>(static_cast<uint32_t>(in.nowMs - run_.startedMs) / 1000UL);
    float litres = run_.litres;
    if (run_.cloudCommand) {
        reporter_.ack(run_.commandId, "completed", toString(reason), litres, duration);
    } else {
        reporter_.alert("LOCAL_IRRIGATION_END", "info", "Offline fail-safe irrigation finished", false, 0.0f,
                        litres, duration);
    }
    if (reason == StopReason::DryRun) {
        reporter_.logError(ErrorCode::DryRun, static_cast<int32_t>(duration));
        reporter_.alert("DRY_RUN", "critical", "Pump stopped: no water flow detected", true,
                        in.sensors.flowLpm, -1.0f, -1);
    } else if (reason == StopReason::TankLow) {
        reporter_.logError(ErrorCode::TankLow, static_cast<int32_t>(in.sensors.tankPct));
        reporter_.alert("TANK_LOW", "critical", "Pump stopped: tank below minimum level", in.sensors.tankValid,
                        in.sensors.tankPct, -1.0f, -1);
    }
    run_ = RunState();
    lastIrrigationEndMs_ = in.nowMs;
    everIrrigated_ = true;
    reporter_.statusChanged();
}

void SafetyMonitor::handleCommand(const Command& cmd, Inputs in) {
    in.estop = estop_;
    if (dedupe_.seenBefore(cmd.id)) return;       // redelivered command: already handled

    switch (cmd.type) {
        case CommandType::PumpOn: {
            uint32_t duration = 0;
            float litres = 0;
            Reject reject = validatePumpOn(cmd, in, run_, limits_, hard_, valves_.count(), &duration, &litres);
            if (reject != Reject::None) {
                reporter_.logError(ErrorCode::CommandRejected, static_cast<int32_t>(reject));
                if (reject == Reject::TankLow)
                    reporter_.alert("TANK_LOW", "critical", "Pump start refused: tank below minimum level",
                                    in.sensors.tankValid, in.sensors.tankPct, -1.0f, -1);
                reporter_.ack(cmd.id, "rejected", toString(reject), -1.0f, -1);
                return;
            }
            failsafeMode_ = false;
            startRun(in, true, cmd.id, duration, litres, cmd.valve);
            reporter_.ack(cmd.id, "accepted", nullptr, -1.0f, -1);
            return;
        }
        case CommandType::PumpOff:                // stopping is always allowed, even if expired
            if (run_.active) stopRun(StopReason::Command, in);
            pump_.off();
            valves_.closeAll();
            reporter_.ack(cmd.id, "completed", nullptr, -1.0f, -1);
            return;
        case CommandType::EmergencyStop:
            latchEstop(in, "Emergency stop requested from the cloud");
            reporter_.ack(cmd.id, "completed", nullptr, -1.0f, -1);
            return;
        case CommandType::ClearEmergencyStop:
            if (digitalRead(PIN_ESTOP_BUTTON) == LOW) {
                reporter_.ack(cmd.id, "rejected", "estop_button_pressed", -1.0f, -1);
                return;
            }
            if (estop_) {
                estop_ = false;
                config_.saveEstop(false);
                reporter_.logError(ErrorCode::EstopCleared, 0);
            }
            reporter_.ack(cmd.id, "completed", nullptr, -1.0f, -1);
            reporter_.statusChanged();
            return;
        case CommandType::SetConfig:
            if (isExpired(cmd, in.nowEpoch, hard_) || !cmd.hasConfig) {
                reporter_.ack(cmd.id, "rejected", cmd.hasConfig ? "expired" : "missing_config", -1.0f, -1);
                return;
            }
            limits_ = applyConfig(limits_, cmd, hard_);
            config_.saveLimits(limits_);
            reporter_.logError(ErrorCode::ConfigChanged, cmd.configMask);
            reporter_.ack(cmd.id, "completed", nullptr, -1.0f, -1);
            return;
        case CommandType::ValveOpen:
            if (isExpired(cmd, in.nowEpoch, hard_)) { reporter_.ack(cmd.id, "rejected", "expired", -1.0f, -1); return; }
            if (estop_) { reporter_.ack(cmd.id, "rejected", "estop", -1.0f, -1); return; }
            if (!valves_.open(cmd.valve)) { reporter_.ack(cmd.id, "rejected", "invalid_valve", -1.0f, -1); return; }
            reporter_.ack(cmd.id, "completed", nullptr, -1.0f, -1);
            reporter_.statusChanged();
            return;
        case CommandType::ValveClose:
            if (run_.active && run_.valve == cmd.valve) stopRun(StopReason::Command, in);  // never dead-head the pump
            valves_.close(cmd.valve);
            reporter_.ack(cmd.id, "completed", nullptr, -1.0f, -1);
            reporter_.statusChanged();
            return;
        default:
            reporter_.logError(ErrorCode::CommandInvalid, 0);
            reporter_.ack(cmd.id, "rejected", "unknown_command", -1.0f, -1);
            return;
    }
}

void SafetyMonitor::update(Inputs in, uint32_t offlineForMs) {
    // 1. physical emergency-stop button
    if (estopButtonPressed() && !estop_) latchEstop(in, "Emergency stop button pressed");
    in.estop = estop_;

    // 2. supervise the running irrigation
    if (run_.active) {
        if (!pump_.isOn() && !estop_ && static_cast<int32_t>(in.nowMs - pumpStartAtMs_) >= 0) pump_.on();
        run_.litres = in.sensors.totalLitres - litresAtStart_;
        StopReason reason = monitorRun(run_, in, limits_, hard_);
        if (reason != StopReason::None) stopRun(reason, in);
    } else if (pump_.isOn()) {
        pump_.off();  // defensive: the pump must never run without a supervised run
    }
    if (estop_ && (pump_.isOn() || valves_.anyOpen())) {
        pump_.off();
        valves_.closeAll();
    }

    // 3. leak: flow although the pump is off
    if (leakDetected(pump_.isOn() || run_.active, in.sensors.flowLpm, in.nowMs, &leakSinceMs_, hard_)) {
        if (!leakReported_) {
            leakReported_ = true;
            reporter_.logError(ErrorCode::Leak, static_cast<int32_t>(in.sensors.flowLpm * 100));
            reporter_.alert("LEAK", "warning", "Water flow detected while the pump is off", true,
                            in.sensors.flowLpm, -1.0f, -1);
        }
    } else if (leakSinceMs_ == 0) {
        leakReported_ = false;
    }

    // 4. offline fail-safe
    bool offline = offlineForMs >= hard_.offlineGraceMs;
    if (offline != failsafeMode_ && !run_.active) {
        failsafeMode_ = offline;
        reporter_.statusChanged();
    }
    FailsafeDecision d = offlineFailsafe(in, run_, limits_, hard_, offlineForMs,
                                         static_cast<uint32_t>(in.nowMs - lastIrrigationEndMs_), everIrrigated_);
    if (d.irrigate) {
        reporter_.logError(ErrorCode::FailsafeRun, static_cast<int32_t>(in.sensors.soilPct));
        reporter_.alert("LOCAL_IRRIGATION_START", "warning",
                        "Cloud unreachable and soil critically dry: offline fail-safe irrigation started", true,
                        in.sensors.soilPct, -1.0f, -1);
        startRun(in, false, nullptr, d.durationS, d.maxLitres, 0);
    }
}

}  // namespace si
