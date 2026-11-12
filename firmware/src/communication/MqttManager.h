// MQTT over TLS with per-device credentials, Last-Will and automatic reconnection.
//
//   publish  smartirrigation/{id}/telemetry | status (retained) | ack | alerts
//   subscribe smartirrigation/{id}/commands (QoS 1)
//
// PubSubClient publishes at QoS 0. Acknowledgements and alerts must not be lost, so a publish
// that fails is reported to the caller, which queues it and retries after the reconnect
// (see the pending queue in main.cpp).
#pragma once
#include <Arduino.h>
#include <PubSubClient.h>
#include <WiFiClientSecure.h>

#include "DeviceAuth.h"

namespace si {

typedef void (*CommandHandler)(const char* payload, size_t length);

class MqttManager {
public:
    MqttManager();
    void begin(CommandHandler handler);
    /// Keeps the connection alive. Returns true exactly once after each successful (re)connect.
    bool loop(uint32_t nowMs, bool wifiUp, bool clockSynced);
    bool connected() { return client_.connected(); }
    bool publish(const char* topic, const char* payload, bool retained = false);
    const Topics& topics() const { return topics_; }
    /// Milliseconds since the broker was last reachable (0 while connected).
    uint32_t offlineForMs(uint32_t nowMs);
    int state() { return client_.state(); }

private:
    static void onMessage(char* topic, uint8_t* payload, unsigned int length);
    static MqttManager* instance_;
    WiFiClientSecure tls_;
    PubSubClient client_;
    Topics topics_;
    CommandHandler handler_ = nullptr;
    uint32_t lastAttemptMs_ = 0;
    uint32_t lastConnectedMs_ = 0;
    bool everConnected_ = false;
    bool wasConnected_ = false;
    char lastWill_[96];
};

}  // namespace si
