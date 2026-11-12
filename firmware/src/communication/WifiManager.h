// Wi-Fi station with automatic, non-blocking reconnection and NTP time.
#pragma once
#include <Arduino.h>

namespace si {

class WifiManager {
public:
    void begin(const char* ssid, const char* password);
    void loop(uint32_t nowMs);
    bool connected() const;
    int rssi() const;
    const char* ip();
    /// Unix time in seconds, 0 until the clock has been set by NTP.
    uint32_t epoch() const;

private:
    const char* ssid_ = nullptr;
    const char* password_ = nullptr;
    uint32_t lastAttemptMs_ = 0;
    bool wasConnected_ = false;
    char ip_[20] = "0.0.0.0";
};

}  // namespace si
