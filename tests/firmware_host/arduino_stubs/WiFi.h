#pragma once
#include "Arduino.h"
#define WL_CONNECTED 3
typedef enum { WIFI_OFF, WIFI_STA } wifi_mode_t;
class IPAddress { public: String toString() const; };
class WiFiClass {
public:
    void persistent(bool enable);
    bool mode(wifi_mode_t mode);
    bool setAutoReconnect(bool enable);
    int begin(const char* ssid, const char* password);
    bool disconnect();
    int status();
    int8_t RSSI();
    IPAddress localIP();
};
extern WiFiClass WiFi;
