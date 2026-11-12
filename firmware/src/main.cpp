// =====================================================================================
// Smart Irrigation controller – ESP32 DevKit V1
//
//   safety task (250 ms)  sensors -> SafetyMonitor (pump / valves, local rules, fail-safe)
//   loop()                Wi-Fi, MQTT (TLS), telemetry, status, offline buffer, serial console
//
// The safety task never touches the network; everything it wants to report is queued and sent
// by loop(). A stalled connection therefore cannot delay a pump stop.
// =====================================================================================
#include <Arduino.h>
#include <esp_system.h>
#include <esp_task_wdt.h>

#include "config.h"
#include "actuators/Actuators.h"
#include "communication/DeviceAuth.h"
#include "communication/MqttManager.h"
#include "communication/Payloads.h"
#include "communication/WifiManager.h"
#include "safety/SafetyMonitor.h"
#include "sensors/SensorManager.h"
#include "storage/ConfigStore.h"
#include "storage/ErrorLog.h"
#include "storage/RingBuffer.h"

using namespace si;

// ---- shared state (protected by stateMutex) ---------------------------------------------
static SemaphoreHandle_t stateMutex;
struct Guard {
    Guard() { xSemaphoreTakeRecursive(stateMutex, portMAX_DELAY); }
    ~Guard() { xSemaphoreGiveRecursive(stateMutex); }
};

struct OutMessage {
    char topic[80];
    char payload[420];
    bool retained;
};

static const uint8_t VALVE_PINS[] = {PIN_VALVE_1, PIN_VALVE_2};
static SensorManager sensors;
static PumpController pump(PIN_PUMP, PUMP_ACTIVE_HIGH);
static ValveController valves(VALVE_PINS, VALVE_COUNT, VALVE_ACTIVE_HIGH);
static ConfigStore configStore;
static ErrorLog errorLog;
static WifiManager wifi;
static MqttManager mqtt;
static RingBuffer<TelemetryRecord, OFFLINE_BUFFER_CAPACITY> offlineBuffer;
static RingBuffer<OutMessage, 8> outbox;           // acks + alerts waiting for delivery
static volatile bool statusDirty = true;
static volatile uint32_t offlineForMs = 0;
static volatile uint32_t currentEpoch = 0;
static uint32_t telemetrySeq = 0;

// ---- reporter: called from the safety task and the command handler; never blocks ----------
class QueueReporter : public Reporter {
public:
    void ack(const char* commandId, const char* status, const char* reason, float litres,
             long durationS) override {
        OutMessage m;
        m.retained = false;
        snprintf(m.topic, sizeof(m.topic), "%s", mqtt.topics().ack);
        if (payloads::buildAck(m.payload, sizeof(m.payload), deviceIdentity(), commandId, status, reason,
                               litres, durationS, currentEpoch) > 0)
            enqueue(m);
    }
    void alert(const char* code, const char* severity, const char* message, bool hasValue, float value,
               float litres, long durationS) override {
        OutMessage m;
        m.retained = false;
        snprintf(m.topic, sizeof(m.topic), "%s", mqtt.topics().alerts);
        if (payloads::buildAlert(m.payload, sizeof(m.payload), deviceIdentity(), code, severity, message,
                                 hasValue, value, litres, durationS, currentEpoch) > 0)
            enqueue(m);
    }
    void statusChanged() override { statusDirty = true; }
    void logError(ErrorCode code, int32_t detail) override { errorLog.log(code, detail, currentEpoch); }

private:
    void enqueue(const OutMessage& m) {
        Guard g;
        if (!outbox.push(m)) errorLog.log(ErrorCode::BufferOverflow, 1, currentEpoch);
    }
};

static QueueReporter reporter;
static SafetyMonitor safetyMonitor(pump, valves, configStore, reporter);

static safety::Inputs currentInputs(uint32_t nowMs) {
    safety::Inputs in;
    in.sensors = sensors.snapshot();
    in.estop = safetyMonitor.estop();
    in.nowMs = nowMs;
    in.nowEpoch = currentEpoch;
    return in;
}

// ---- safety task -----------------------------------------------------------------------------
static void safetyTask(void*) {
    esp_task_wdt_add(nullptr);
    TickType_t lastWake = xTaskGetTickCount();
    for (;;) {
        {
            Guard g;
            uint32_t now = millis();
            sensors.update(now);
            safetyMonitor.update(currentInputs(now), offlineForMs);
        }
        esp_task_wdt_reset();
        vTaskDelayUntil(&lastWake, pdMS_TO_TICKS(SAFETY_INTERVAL_MS));
    }
}

// ---- MQTT command callback (runs inside mqtt.loop()) --------------------------------------------
static void onCommand(const char* payload, size_t length) {
    Command cmd;
    if (!payloads::parseCommand(payload, length, &cmd)) {
        Serial.println("[cmd] invalid command payload ignored");
        errorLog.log(ErrorCode::CommandInvalid, static_cast<int32_t>(length), currentEpoch);
        return;
    }
    Serial.printf("[cmd] %s type=%d\n", cmd.id, static_cast<int>(cmd.type));
    Guard g;
    safetyMonitor.handleCommand(cmd, currentInputs(millis()));
}

// ---- publishing helpers ---------------------------------------------------------------------------
static void publishStatus() {
    char buf[420];
    payloads::SensorHealth health;
    bool failsafe, estop, pumpOn;
    {
        Guard g;
        health = sensors.health();
        failsafe = safetyMonitor.failsafeMode();
        estop = safetyMonitor.estop();
        pumpOn = safetyMonitor.pumpOn();
    }
    if (payloads::buildStatus(buf, sizeof(buf), deviceIdentity(), true, FIRMWARE_VERSION, wifi.ip(), wifi.rssi(),
                              millis() / 1000UL, health, failsafe, estop, pumpOn, currentEpoch) > 0 &&
        mqtt.publish(mqtt.topics().status, buf, true)) {
        statusDirty = false;
    }
}

static TelemetryRecord captureTelemetry() {
    Guard g;
    TelemetryRecord rec;
    rec.epoch = currentEpoch;
    rec.seq = ++telemetrySeq;
    rec.sensors = sensors.snapshot();
    rec.pump = safetyMonitor.pumpOn();
    rec.valve = safetyMonitor.valveOpen();
    return rec;
}

static bool publishTelemetry(const TelemetryRecord& rec, bool buffered) {
    char buf[512];
    if (payloads::buildTelemetry(buf, sizeof(buf), deviceIdentity(), rec, buffered) == 0) return false;
    return mqtt.publish(mqtt.topics().telemetry, buf, false);
}

/// Sends queued acknowledgements / alerts. The mutex is NOT held during network I/O.
static void flushOutbox() {
    for (uint8_t i = 0; i < 4; ++i) {
        OutMessage m;
        {
            Guard g;
            if (!outbox.peek(m)) return;
        }
        if (!mqtt.publish(m.topic, m.payload, m.retained)) return;  // keep it for the next attempt
        Guard g;
        outbox.drop();
    }
}

/// Replays readings recorded while offline (a few per loop so live traffic is not starved).
static void replayOfflineBuffer() {
    for (uint8_t i = 0; i < 3; ++i) {
        TelemetryRecord rec;
        {
            Guard g;
            if (!offlineBuffer.peek(rec)) return;
        }
        if (!publishTelemetry(rec, true)) return;
        Guard g;
        offlineBuffer.drop();
    }
}

// ---- serial console: calibration and diagnostics (docs/hardware/SENSOR_CALIBRATION.md) ---------------
static void printHelp() {
    Serial.println(F("Commands: status | log | cal show | cal soil dry | cal soil wet | cal tank empty | "
                     "cal tank full | cal flow <pulses-per-litre> | help"));
}

static void handleConsole(const String& line) {
    Guard g;
    CalibrationData c = configStore.loadCalibration();
    if (line == "help") {
        printHelp();
    } else if (line == "log") {
        errorLog.dump(Serial);
    } else if (line == "status") {
        const SensorSnapshot& s = sensors.snapshot();
        Serial.printf("fw %s  wifi=%d mqtt=%d (state %d)  estop=%d pump=%d  boots=%lu\n", FIRMWARE_VERSION,
                      wifi.connected(), mqtt.connected(), mqtt.state(), safetyMonitor.estop(),
                      safetyMonitor.pumpOn(), static_cast<unsigned long>(configStore.bootCount()));
        Serial.printf("soil %.1f %% (raw %d, %s)  temp %.1f C  hum %.1f %% (%s)  light %.0f lx (%s)\n", s.soilPct,
                      sensors.soil.raw(), s.soilValid ? "ok" : "FAULT", s.temperatureC, s.humidityPct,
                      s.temperatureValid ? "ok" : "FAULT", s.lightLux, s.lightValid ? "ok" : "FAULT");
        Serial.printf("rain %d (%.0f %%, raw %d)  flow %.2f L/min  total %.2f L  tank %.1f %% (%.1f cm, %s)\n",
                      s.rain, s.rainLevelPct, sensors.rain.raw(), s.flowLpm, s.totalLitres, s.tankPct,
                      sensors.tank.distanceCm(), s.tankValid ? "ok" : "FAULT");
        const Limits& l = safetyMonitor.limits();
        Serial.printf("limits: %lus  %.0f L  tank>=%.0f %%  moisture %.0f..%.0f %%  offline buffer %u/%u\n",
                      static_cast<unsigned long>(l.maxDurationS), l.maxLitres, l.minTankPct, l.moistureMinPct,
                      l.moistureTargetPct, static_cast<unsigned>(offlineBuffer.size()),
                      static_cast<unsigned>(offlineBuffer.capacity()));
    } else if (line == "cal show") {
        Serial.printf("soil dry=%d wet=%d | tank empty=%.1f cm full=%.1f cm | flow %.1f pulses/L\n", c.soil.rawDry,
                      c.soil.rawWet, c.tankEmptyCm, c.tankFullCm, c.flowPulsesPerLitre);
    } else if (line == "cal soil dry" || line == "cal soil wet") {
        int raw = sensors.soil.raw();
        if (line.endsWith("dry")) c.soil.rawDry = raw; else c.soil.rawWet = raw;
        configStore.saveCalibration(c);
        sensors.soil.setCalibration(c.soil);
        Serial.printf("soil %s point stored: raw %d\n", line.endsWith("dry") ? "DRY" : "WET", raw);
    } else if (line == "cal tank empty" || line == "cal tank full") {
        float d = sensors.tank.distanceCm();
        if (d <= 1.0f) { Serial.println("no valid echo - check the ultrasonic sensor"); return; }
        if (line.endsWith("empty")) c.tankEmptyCm = d; else c.tankFullCm = d;
        if (c.tankEmptyCm <= c.tankFullCm) { Serial.println("rejected: empty distance must be larger than full"); return; }
        configStore.saveCalibration(c);
        sensors.tank.setGeometry(c.tankEmptyCm, c.tankFullCm);
        Serial.printf("tank %s distance stored: %.1f cm\n", line.endsWith("empty") ? "EMPTY" : "FULL", d);
    } else if (line.startsWith("cal flow ")) {
        float ppl = line.substring(9).toFloat();
        if (ppl < 50.0f || ppl > 5000.0f) { Serial.println("rejected: expected 50..5000 pulses per litre"); return; }
        c.flowPulsesPerLitre = ppl;
        configStore.saveCalibration(c);
        sensors.flow.setPulsesPerLitre(ppl);
        Serial.printf("flow calibration stored: %.1f pulses/L\n", ppl);
    } else if (line.length() > 0) {
        Serial.println("unknown command");
        printHelp();
    }
}

static void pollConsole() {
    static String line;
    while (Serial.available() > 0) {
        char ch = static_cast<char>(Serial.read());
        if (ch == '\n' || ch == '\r') {
            line.trim();
            if (line.length() > 0) handleConsole(line);
            line = "";
        } else if (line.length() < 64) {
            line += ch;
        }
    }
}

// ---- setup / loop -------------------------------------------------------------------------------------
void setup() {
    // Outputs first: pump and valves are driven to OFF before anything else happens.
    pump.begin();
    valves.begin();
    pinMode(PIN_STATUS_LED, OUTPUT);

    Serial.begin(115200);
    delay(200);
    Serial.printf("\nSmart Irrigation controller %s  device %s\n", FIRMWARE_VERSION, DEVICE_ID);

    stateMutex = xSemaphoreCreateRecursiveMutex();
    configStore.begin();
    errorLog.begin();
    esp_reset_reason_t reason = esp_reset_reason();
    bool watchdog = reason == ESP_RST_TASK_WDT || reason == ESP_RST_INT_WDT || reason == ESP_RST_WDT;
    errorLog.log(watchdog ? ErrorCode::WatchdogReset : ErrorCode::Boot, static_cast<int32_t>(reason), 0);

    CalibrationData c = configStore.loadCalibration();
    sensors.begin();
    sensors.soil.setCalibration(c.soil);
    sensors.tank.setGeometry(c.tankEmptyCm, c.tankFullCm);
    sensors.flow.setPulsesPerLitre(c.flowPulsesPerLitre);
    safetyMonitor.begin();

#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
    esp_task_wdt_config_t wdt = {};
    wdt.timeout_ms = WATCHDOG_TIMEOUT_S * 1000;
    wdt.trigger_panic = true;
    esp_task_wdt_reconfigure(&wdt);
#else
    esp_task_wdt_init(WATCHDOG_TIMEOUT_S, true);
#endif
    esp_task_wdt_add(nullptr);  // loop task
    xTaskCreatePinnedToCore(safetyTask, "safety", 6144, nullptr, 3, nullptr, 1);

    wifi.begin(WIFI_SSID, WIFI_PASSWORD);
    mqtt.begin(onCommand);
    printHelp();
}

void loop() {
    static uint32_t lastTelemetryMs = 0, lastBufferMs = 0, lastStatusMs = 0;
    static bool wasOnline = false;
    uint32_t now = millis();
    esp_task_wdt_reset();

    wifi.loop(now);
    currentEpoch = wifi.epoch();
    bool justConnected = mqtt.loop(now, wifi.connected(), currentEpoch != 0);
    bool online = mqtt.connected();
    offlineForMs = mqtt.offlineForMs(now);

    if (wasOnline && !online) errorLog.log(wifi.connected() ? ErrorCode::MqttLost : ErrorCode::WifiLost, mqtt.state(), currentEpoch);
    wasOnline = online;

    if (online) {
        if (justConnected || statusDirty || now - lastStatusMs >= STATUS_INTERVAL_MS) {
            lastStatusMs = now;
            publishStatus();
        }
        flushOutbox();
        replayOfflineBuffer();
        bool pumpOn;
        { Guard g; pumpOn = safetyMonitor.pumpOn(); }
        uint32_t interval = pumpOn ? TELEMETRY_ACTIVE_INTERVAL_MS : TELEMETRY_INTERVAL_MS;
        if (justConnected || now - lastTelemetryMs >= interval) {
            lastTelemetryMs = now;
            publishTelemetry(captureTelemetry(), false);
        }
    } else if (now - lastBufferMs >= OFFLINE_BUFFER_INTERVAL_MS) {
        // Offline: keep a thinned-out history; it is replayed (flagged "buffered") after reconnecting.
        lastBufferMs = now;
        TelemetryRecord rec = captureTelemetry();
        Guard g;
        offlineBuffer.push(rec);
    }

    // Status LED: solid = online, slow blink = offline, fast blink = emergency stop latched.
    bool estop;
    { Guard g; estop = safetyMonitor.estop(); }
    digitalWrite(PIN_STATUS_LED, estop ? ((now / 150) % 2) : (online ? HIGH : ((now / 1000) % 2)));

    pollConsole();
    delay(10);
}
