// Copy this file to secrets.h (which is git-ignored) and fill in the values.
// DEVICE_ID / DEVICE_SECRET / FARM_ID / ZONE_ID are shown once when the device is registered in
// the web application (Devices -> Register device).
#pragma once

#define WIFI_SSID       "your-wifi-name"
#define WIFI_PASSWORD   "your-wifi-password"

#define MQTT_HOST       "192.168.1.10"     // broker host name or IP (must match the server certificate)
#define MQTT_PORT       8883               // TLS
#define DEVICE_ID       "esp32-xxxxxxxx"   // MQTT username + client id + topic segment
#define DEVICE_SECRET   "paste-the-device-secret-here"
#define FARM_ID         "00000000-0000-0000-0000-000000000000"
#define ZONE_ID         "00000000-0000-0000-0000-000000000000"

// CA certificate that signed the broker certificate (mqtt/certs/ca.crt), PEM format.
static const char MQTT_CA_CERT[] = R"EOF_CERT(
-----BEGIN CERTIFICATE-----
...paste the contents of mqtt/certs/ca.crt here...
-----END CERTIFICATE-----
)EOF_CERT";
