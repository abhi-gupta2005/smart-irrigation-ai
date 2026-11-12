#include "WifiManager.h"

#include <WiFi.h>
#include <time.h>

#include "config.h"

namespace si {

void WifiManager::begin(const char* ssid, const char* password) {
    ssid_ = ssid;
    password_ = password;
    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(ssid_, password_);
    lastAttemptMs_ = millis();
    Serial.printf("[wifi] connecting to %s\n", ssid_);
}

void WifiManager::loop(uint32_t nowMs) {
    bool up = WiFi.status() == WL_CONNECTED;
    if (up && !wasConnected_) {
        snprintf(ip_, sizeof(ip_), "%s", WiFi.localIP().toString().c_str());
        Serial.printf("[wifi] connected, ip=%s rssi=%d dBm\n", ip_, WiFi.RSSI());
        configTime(0, 0, NTP_SERVER_1, NTP_SERVER_2);  // UTC; needed for TLS and command expiry
    } else if (!up && wasConnected_) {
        Serial.println("[wifi] connection lost");
    }
    wasConnected_ = up;
    if (!up && nowMs - lastAttemptMs_ >= WIFI_RETRY_INTERVAL_MS) {
        lastAttemptMs_ = nowMs;
        WiFi.disconnect();
        WiFi.begin(ssid_, password_);
    }
}

bool WifiManager::connected() const { return WiFi.status() == WL_CONNECTED; }

int WifiManager::rssi() const { return connected() ? WiFi.RSSI() : -127; }

const char* WifiManager::ip() { return ip_; }

uint32_t WifiManager::epoch() const {
    time_t now = time(nullptr);
    return now >= static_cast<time_t>(MIN_VALID_EPOCH) ? static_cast<uint32_t>(now) : 0;
}

}  // namespace si
