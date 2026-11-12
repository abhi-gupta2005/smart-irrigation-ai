#include "ErrorLog.h"

namespace si {

static const char* kNamespace = "si-errlog";

const char* ErrorLog::name(ErrorCode code) {
    switch (code) {
        case ErrorCode::Boot: return "BOOT";
        case ErrorCode::WifiLost: return "WIFI_LOST";
        case ErrorCode::MqttLost: return "MQTT_LOST";
        case ErrorCode::MqttPublishFailed: return "MQTT_PUBLISH_FAILED";
        case ErrorCode::SensorFault: return "SENSOR_FAULT";
        case ErrorCode::DryRun: return "DRY_RUN";
        case ErrorCode::TankLow: return "TANK_LOW";
        case ErrorCode::Leak: return "LEAK";
        case ErrorCode::EstopSet: return "ESTOP_SET";
        case ErrorCode::EstopCleared: return "ESTOP_CLEARED";
        case ErrorCode::CommandRejected: return "COMMAND_REJECTED";
        case ErrorCode::CommandInvalid: return "COMMAND_INVALID";
        case ErrorCode::BufferOverflow: return "BUFFER_OVERFLOW";
        case ErrorCode::FailsafeRun: return "FAILSAFE_RUN";
        case ErrorCode::WatchdogReset: return "WATCHDOG_RESET";
        case ErrorCode::ConfigChanged: return "CONFIG_CHANGED";
        default: return "NONE";
    }
}

void ErrorLog::begin() {
    prefs_.begin(kNamespace, false);
    count_ = prefs_.getUChar("count", 0);
    next_ = prefs_.getUChar("next", 0);
    if (count_ > kCapacity || next_ >= kCapacity ||
        prefs_.getBytes("entries", entries_, sizeof(entries_)) != sizeof(entries_)) {
        count_ = 0;
        next_ = 0;
        memset(entries_, 0, sizeof(entries_));
    }
}

void ErrorLog::persist() {
    prefs_.putBytes("entries", entries_, sizeof(entries_));
    prefs_.putUChar("count", count_);
    prefs_.putUChar("next", next_);
}

void ErrorLog::log(ErrorCode code, int32_t detail, uint32_t epoch) {
    ErrorEntry e;
    e.epoch = epoch;
    e.uptimeS = millis() / 1000UL;
    e.code = static_cast<uint8_t>(code);
    e.detail = detail;
    entries_[next_] = e;
    next_ = static_cast<uint8_t>((next_ + 1) % kCapacity);
    if (count_ < kCapacity) ++count_;
    persist();
    Serial.printf("[log] %s detail=%ld uptime=%lus\n", name(code), static_cast<long>(detail),
                  static_cast<unsigned long>(e.uptimeS));
}

void ErrorLog::dump(Print& out) const {
    out.printf("Error log (%u entries, oldest first):\n", count_);
    uint8_t start = static_cast<uint8_t>((next_ + kCapacity - count_) % kCapacity);
    for (uint8_t i = 0; i < count_; ++i) {
        const ErrorEntry& e = entries_[(start + i) % kCapacity];
        out.printf("  epoch=%lu uptime=%lus %s detail=%ld\n", static_cast<unsigned long>(e.epoch),
                   static_cast<unsigned long>(e.uptimeS), name(static_cast<ErrorCode>(e.code)),
                   static_cast<long>(e.detail));
    }
}

}  // namespace si
