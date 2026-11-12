// =====================================================================================
// Smart Irrigation controller – compile-time configuration
// Board: ESP32 DevKit V1 (30-pin, ESP-WROOM-32).  See docs/hardware/PIN_MAPPING.md
// =====================================================================================
#pragma once
#include <stdint.h>

#define FIRMWARE_VERSION "1.0.0"

// ---- Pin mapping ------------------------------------------------------------------
// Analog inputs use ADC1 only (GPIO32-39): ADC2 cannot be used while Wi-Fi is active.
// Strapping pins (0, 2, 5, 12, 15) and flash pins (6-11) are avoided for sensors/actuators.
#define PIN_SOIL_MOISTURE   34   // ADC1_CH6, input only – capacitive probe AOUT (3.3 V supply)
#define PIN_RAIN_ANALOG     35   // ADC1_CH7, input only – rain board AO
#define PIN_RAIN_POWER      25   // powers the rain board only while sampling (less electrode corrosion)
#define PIN_DHT             4    // DHT22 data, 10 k pull-up to 3.3 V
#define PIN_I2C_SDA         21   // BH1750 SDA
#define PIN_I2C_SCL         22   // BH1750 SCL
#define PIN_FLOW_SENSOR     18   // YF-S201 pulse output through a 10 k / 20 k divider (5 V -> 3.3 V)
#define PIN_TANK_TRIG       16   // ultrasonic TRIG (3.3 V logic is accepted by HC-SR04 / JSN-SR04T)
#define PIN_TANK_ECHO       17   // ultrasonic ECHO through a 1 k / 2 k divider (5 V -> 3.3 V)
#define PIN_TANK_FLOAT      32   // optional float switch to GND = tank empty (internal pull-up)
#define PIN_PUMP            26   // gate of the pump MOSFET (10 k pull-down: OFF while the ESP32 boots)
#define PIN_VALVE_1         27   // gate of valve 1 MOSFET
#define PIN_VALVE_2         33   // gate of valve 2 MOSFET
#define PIN_ESTOP_BUTTON    13   // emergency-stop push button to GND (internal pull-up)
#define PIN_STATUS_LED      2    // on-board LED

#define PUMP_ACTIVE_HIGH    true // MOSFET low-side switch. For an active-LOW relay board set false.
#define VALVE_ACTIVE_HIGH   true
#define VALVE_COUNT         2
#define TANK_FLOAT_INSTALLED false

// ---- Hard safety limits (cannot be raised by the cloud) ---------------------------------
#define HARD_MAX_DURATION_S     1800UL   // absolute maximum pump run time
#define HARD_MAX_LITRES         500.0f   // absolute maximum volume per run
#define DRY_RUN_GRACE_MS        10000UL  // pump on + no flow for this long -> stop (dry-run protection)
#define NO_FLOW_LPM             0.3f
#define LEAK_FLOW_LPM           0.5f     // flow with the pump off ...
#define LEAK_CONFIRM_MS         30000UL  // ... for this long -> leak alert
#define VALVE_LEAD_MS           500UL    // open the valve this long before starting the pump

// ---- Defaults for cloud-adjustable limits (stored in NVS, synced by set_config) -----------
#define DEFAULT_MAX_DURATION_S    900UL
#define DEFAULT_MAX_LITRES        150.0f
#define DEFAULT_MIN_TANK_PCT      15.0f
#define DEFAULT_MOISTURE_MIN_PCT  30.0f
#define DEFAULT_MOISTURE_TARGET_PCT 55.0f
#define DEFAULT_MIN_INTERVAL_MIN  60UL

// ---- Offline fail-safe ------------------------------------------------------------------
#define OFFLINE_GRACE_MS          300000UL  // 5 min without cloud before local rules may irrigate
#define FAILSAFE_DURATION_S       120UL     // short, conservative run
#define FAILSAFE_CRITICAL_FACTOR  0.8f      // irrigate only below 80 % of the minimum threshold
#define FAILSAFE_MIN_INTERVAL_MS  3600000UL // at most one fail-safe run per hour

// ---- Timing ------------------------------------------------------------------------------
#define SENSOR_FAST_INTERVAL_MS   1000UL   // soil, rain, tank, flow
#define SENSOR_SLOW_INTERVAL_MS   2500UL   // DHT22 (max. 0.5 Hz), BH1750
#define SAFETY_INTERVAL_MS        250UL
#define TELEMETRY_INTERVAL_MS     15000UL  // while idle
#define TELEMETRY_ACTIVE_INTERVAL_MS 5000UL // while the pump runs
#define OFFLINE_BUFFER_INTERVAL_MS 60000UL // sampling rate of the offline buffer
#define STATUS_INTERVAL_MS        60000UL
#define WIFI_RETRY_INTERVAL_MS    10000UL
#define MQTT_RETRY_INTERVAL_MS    5000UL
#define WATCHDOG_TIMEOUT_S        15

// ---- Sensor calibration defaults (override per device via Serial calibration, see docs) ----
#define SOIL_RAW_DRY              3050   // ADC reading in dry air
#define SOIL_RAW_WET              1350   // ADC reading in water
#define RAIN_RAW_DRY              4000
#define RAIN_RAW_WET              1500
#define RAIN_ON_PCT               30.0f  // wetness above which rain is reported
#define RAIN_OFF_PCT              15.0f  // hysteresis
#define FLOW_PULSES_PER_LITRE     450.0f // YF-S201: f = 7.5 x Q[L/min]
#define TANK_EMPTY_DISTANCE_CM    100.0f // sensor-to-water distance when the tank is empty
#define TANK_FULL_DISTANCE_CM     20.0f  // ... when full (>= blind zone of the sensor)

// ---- Buffers -------------------------------------------------------------------------------
#define OFFLINE_BUFFER_CAPACITY   240    // 4 h at one record per minute
#define MQTT_BUFFER_SIZE          1024
#define TOPIC_ROOT                "smartirrigation"
#define NTP_SERVER_1              "pool.ntp.org"
#define NTP_SERVER_2              "time.google.com"
#define MIN_VALID_EPOCH           1700000000UL
