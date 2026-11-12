// Error log: the last events are kept in RAM, mirrored to NVS and printed on the serial port,
// so a fault can still be read out after a reset ("log" on the serial console).
#pragma once
#include <Arduino.h>
#include <Preferences.h>

namespace si {

enum class ErrorCode : uint8_t {
    None = 0, Boot, WifiLost, MqttLost, MqttPublishFailed, SensorFault, DryRun, TankLow, Leak, EstopSet,
    EstopCleared, CommandRejected, CommandInvalid, BufferOverflow, FailsafeRun, WatchdogReset, ConfigChanged
};

struct ErrorEntry {
    uint32_t epoch;     // 0 when the clock was not synced
    uint32_t uptimeS;
    uint8_t code;
    int32_t detail;
};

class ErrorLog {
public:
    static const uint8_t kCapacity = 16;
    void begin();
    void log(ErrorCode code, int32_t detail, uint32_t epoch);
    void dump(Print& out) const;
    static const char* name(ErrorCode code);

private:
    void persist();
    Preferences prefs_;
    ErrorEntry entries_[kCapacity];
    uint8_t count_ = 0;
    uint8_t next_ = 0;
};

}  // namespace si
