// Device identity and credentials.
//
// Every controller has its own MQTT username (= device id) and password (= device secret), issued
// by the web application when the device is registered. The broker's ACL only lets the device use
// smartirrigation/<its own id>/#, and the TLS connection is verified against the CA certificate
// compiled into the firmware, so credentials are never sent to an impostor broker.
#pragma once
#include <stdio.h>

#include "config.h"
#include "secrets.h"
#include "Payloads.h"

namespace si {

struct Topics {
    char telemetry[80];
    char status[80];
    char commands[80];
    char ack[80];
    char alerts[80];
};

inline void buildTopics(Topics& t) {
    snprintf(t.telemetry, sizeof(t.telemetry), "%s/%s/telemetry", TOPIC_ROOT, DEVICE_ID);
    snprintf(t.status, sizeof(t.status), "%s/%s/status", TOPIC_ROOT, DEVICE_ID);
    snprintf(t.commands, sizeof(t.commands), "%s/%s/commands", TOPIC_ROOT, DEVICE_ID);
    snprintf(t.ack, sizeof(t.ack), "%s/%s/ack", TOPIC_ROOT, DEVICE_ID);
    snprintf(t.alerts, sizeof(t.alerts), "%s/%s/alerts", TOPIC_ROOT, DEVICE_ID);
}

inline payloads::Identity deviceIdentity() {
    payloads::Identity id = {DEVICE_ID, FARM_ID, ZONE_ID};
    return id;
}

}  // namespace si
