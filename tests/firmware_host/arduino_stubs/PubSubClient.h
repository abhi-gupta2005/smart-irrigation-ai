#pragma once
#include "WiFiClientSecure.h"
class PubSubClient {
public:
    explicit PubSubClient(Client& client);
    PubSubClient& setServer(const char* domain, uint16_t port);
    PubSubClient& setCallback(void (*callback)(char*, uint8_t*, unsigned int));
    bool setBufferSize(uint16_t size);
    PubSubClient& setKeepAlive(uint16_t seconds);
    PubSubClient& setSocketTimeout(uint16_t seconds);
    bool connect(const char* id, const char* user, const char* pass, const char* willTopic, uint8_t willQos,
                 bool willRetain, const char* willMessage, bool cleanSession);
    bool publish(const char* topic, const char* payload, bool retained);
    bool subscribe(const char* topic, uint8_t qos);
    bool loop();
    bool connected();
    int state();
};
