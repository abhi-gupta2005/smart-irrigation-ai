#include "MqttManager.h"

namespace si {

MqttManager* MqttManager::instance_ = nullptr;

MqttManager::MqttManager() : client_(tls_) {}

void MqttManager::begin(CommandHandler handler) {
    instance_ = this;
    handler_ = handler;
    buildTopics(topics_);
    tls_.setCACert(MQTT_CA_CERT);  // the broker certificate must chain to this CA
    client_.setServer(MQTT_HOST, MQTT_PORT);
    client_.setBufferSize(MQTT_BUFFER_SIZE);
    client_.setKeepAlive(30);
    client_.setSocketTimeout(8);
    client_.setCallback(onMessage);
    payloads::SensorHealth none = {false, false, false, false, false, false};
    payloads::buildStatus(lastWill_, sizeof(lastWill_), deviceIdentity(), false, "", "", 0, 0, none, false,
                          false, false, 0);
}

void MqttManager::onMessage(char* topic, uint8_t* payload, unsigned int length) {
    if (instance_ == nullptr || instance_->handler_ == nullptr) return;
    if (strcmp(topic, instance_->topics_.commands) != 0) return;  // only our own command topic
    instance_->handler_(reinterpret_cast<const char*>(payload), length);
}

bool MqttManager::loop(uint32_t nowMs, bool wifiUp, bool clockSynced) {
    bool justConnected = false;
    if (client_.connected()) {
        client_.loop();
        lastConnectedMs_ = nowMs;
        wasConnected_ = true;
        return false;
    }
    if (wasConnected_) {
        wasConnected_ = false;
        Serial.printf("[mqtt] disconnected (state %d)\n", client_.state());
    }
    // TLS certificate validation needs a valid clock, so wait for NTP before the first attempt.
    if (!wifiUp || !clockSynced || nowMs - lastAttemptMs_ < MQTT_RETRY_INTERVAL_MS) return false;
    lastAttemptMs_ = nowMs;
    Serial.printf("[mqtt] connecting to %s:%d as %s\n", MQTT_HOST, MQTT_PORT, DEVICE_ID);
    // clean session: commands queued while the device was offline must not be executed later
    if (client_.connect(DEVICE_ID, DEVICE_ID, DEVICE_SECRET, topics_.status, 1, true, lastWill_, true)) {
        client_.subscribe(topics_.commands, 1);
        everConnected_ = true;
        wasConnected_ = true;
        lastConnectedMs_ = nowMs;
        justConnected = true;
        Serial.println("[mqtt] connected");
    } else {
        Serial.printf("[mqtt] connect failed (state %d)\n", client_.state());
    }
    return justConnected;
}

bool MqttManager::publish(const char* topic, const char* payload, bool retained) {
    if (!client_.connected()) return false;
    return client_.publish(topic, payload, retained);
}

uint32_t MqttManager::offlineForMs(uint32_t nowMs) {
    if (client_.connected()) return 0;
    return everConnected_ ? nowMs - lastConnectedMs_ : nowMs;  // never connected: offline since boot
}

}  // namespace si
