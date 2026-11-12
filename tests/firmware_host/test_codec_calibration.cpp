// Host-side unit tests: JSON codec, payload builders / parser, calibration, filters, ring buffer.
#include <cstring>
#include <string>

#include "check.h"
#include "../../firmware/include/config.h"
#include "../../firmware/src/communication/Payloads.h"
#include "../../firmware/src/core/JsonCodec.h"
#include "../../firmware/src/sensors/Calibration.h"
#include "../../firmware/src/sensors/Filter.h"
#include "../../firmware/src/storage/RingBuffer.h"

using namespace si;

static void test_json_writer() {
    char buf[160];
    JsonWriter w(buf, sizeof(buf));
    w.beginObject();
    w.addString("name", "a \"quoted\" \\ value\n");
    w.addNumber("pi", 3.14159, 2);
    w.addInt("n", -42);
    w.addBool("ok", true);
    w.addNull("none");
    w.addNumberOrNull("bad", 1.0, false);
    w.beginObject("nested"); w.addInt("x", 1); w.endObject();
    w.addNumber("nan", NAN);
    w.endObject();
    CHECK(w.ok());
    CHECK_STR(buf, "{\"name\":\"a \\\"quoted\\\" \\\\ value\\n\",\"pi\":3.14,\"n\":-42,\"ok\":true,"
                   "\"none\":null,\"bad\":null,\"nested\":{\"x\":1},\"nan\":null}");
    CHECK(jsonIsObject(buf, std::strlen(buf)));

    char small[16];
    JsonWriter overflow(small, sizeof(small));
    overflow.beginObject(); overflow.addString("key", "this value does not fit"); overflow.endObject();
    CHECK(!overflow.ok());                       // overflow is reported, never written past the buffer
    CHECK(std::strlen(small) < sizeof(small));
}

static void test_json_reader() {
    const char* json = " { \"a\" : \"x,}y\", \"n\": -12.5e1 , \"t\":true,\"f\":false, \"z\":null,"
                       "\"obj\":{\"n\":7,\"deep\":{\"a\":\"}\"}}, \"arr\":[1,{\"a\":2}], \"last\":\"e\\\"q\" } ";
    size_t len = std::strlen(json);
    char s[32]; double n; bool b;
    CHECK(jsonIsObject(json, len));
    CHECK(jsonGetString(json, len, "a", s, sizeof(s))); CHECK_STR(s, "x,}y");
    CHECK(jsonGetNumber(json, len, "n", &n)); CHECK_NEAR(n, -125.0, 1e-9);
    CHECK(jsonGetBool(json, len, "t", &b) && b); CHECK(jsonGetBool(json, len, "f", &b) && !b);
    CHECK(!jsonGetNumber(json, len, "z", &n));                    // null is not a number
    CHECK(!jsonGetNumber(json, len, "a", &n));                    // string is not a number
    CHECK(!jsonGetString(json, len, "missing", s, sizeof(s)));
    CHECK(jsonGetString(json, len, "last", s, sizeof(s))); CHECK_STR(s, "e\"q");
    JsonSpan obj = jsonFind(json, len, "obj");
    CHECK(obj.found());
    CHECK(jsonGetNumber(obj.start, obj.length, "n", &n)); CHECK_NEAR(n, 7.0, 1e-9);
    CHECK(jsonGetNumber(json, len, "n", &n) && n == -125.0);      // nested "n" does not shadow the top-level one
    char tiny[3];
    CHECK(!jsonGetString(json, len, "a", tiny, sizeof(tiny)));    // refuses to truncate

    const char* bad[] = {"", "[1,2]", "{\"a\":", "{\"a\":\"unterminated}", "{\"a\":1} trailing", "nonsense"};
    for (const char* text : bad) CHECK(!jsonIsObject(text, std::strlen(text)));
}

static void test_command_parser() {
    Command cmd;
    const char* pump = "{\"command_id\":\"6f1c1f0e-7f39-4f0b-9c0a-0d4c3b2a1f00\",\"type\":\"pump_on\",\"valve\":1,"
                       "\"duration_s\":120,\"max_litres\":16.5,\"issued_at\":1794400000,\"expires_at\":1794400120,"
                       "\"zone_id\":\"z\"}";
    CHECK(payloads::parseCommand(pump, std::strlen(pump), &cmd));
    CHECK_STR(cmd.id, "6f1c1f0e-7f39-4f0b-9c0a-0d4c3b2a1f00");
    CHECK(cmd.type == CommandType::PumpOn); CHECK(cmd.durationS == 120); CHECK_NEAR(cmd.maxLitres, 16.5, 1e-5);
    CHECK(cmd.valve == 1); CHECK(cmd.issuedAt == 1794400000UL); CHECK(cmd.expiresAt == 1794400120UL);
    CHECK(!cmd.hasConfig);

    const char* config = "{\"command_id\":\"abc\",\"type\":\"set_config\",\"config\":{\"max_duration_s\":600.0,"
                         "\"max_litres\":60.0,\"min_tank_pct\":20.0,\"moisture_min_pct\":28.5},\"issued_at\":1,\"expires_at\":2}";
    CHECK(payloads::parseCommand(config, std::strlen(config), &cmd));
    CHECK(cmd.type == CommandType::SetConfig && cmd.hasConfig);
    CHECK(cmd.configMask == (CFG_MAX_DURATION | CFG_MAX_LITRES | CFG_MIN_TANK | CFG_MOISTURE_MIN));
    CHECK(cmd.config.maxDurationS == 600); CHECK_NEAR(cmd.config.moistureMinPct, 28.5, 1e-5);

    const char* unknown = "{\"command_id\":\"abc\",\"type\":\"self_destruct\"}";
    CHECK(payloads::parseCommand(unknown, std::strlen(unknown), &cmd)); CHECK(cmd.type == CommandType::Unknown);

    const char* negative = "{\"command_id\":\"abc\",\"type\":\"pump_on\",\"duration_s\":-5,\"max_litres\":-1}";
    CHECK(payloads::parseCommand(negative, std::strlen(negative), &cmd));
    CHECK(cmd.durationS == 0 && cmd.maxLitres == 0.0f);          // negative values are ignored -> rejected later

    const char* invalid[] = {"{\"type\":\"pump_on\"}", "{\"command_id\":\"\",\"type\":\"pump_on\"}",
                             "{\"command_id\":\"abc\"}", "not json", "{\"command_id\":\"abc\",\"type\":\"pump_on\""};
    for (const char* text : invalid) CHECK(!payloads::parseCommand(text, std::strlen(text), &cmd));
    std::string longId = "{\"command_id\":\"" + std::string(60, 'x') + "\",\"type\":\"pump_on\"}";
    CHECK(!payloads::parseCommand(longId.c_str(), longId.size(), &cmd));  // id too long: rejected, not truncated
}

static void test_payload_builders() {
    payloads::Identity id = {"esp32-ab12cd34", "farm-1", "zone-1"};
    TelemetryRecord rec;
    rec.epoch = 1794400000UL; rec.seq = 7;
    rec.sensors.soilPct = 41.26f; rec.sensors.soilValid = true;
    rec.sensors.temperatureValid = false;                         // DHT failed -> null
    rec.sensors.humidityPct = 55.0f; rec.sensors.humidityValid = true;
    rec.sensors.lightLux = 21000.4f; rec.sensors.lightValid = true;
    rec.sensors.rainValid = true; rec.sensors.rain = false; rec.sensors.rainLevelPct = 3.0f;
    rec.sensors.flowLpm = 7.85f; rec.sensors.totalLitres = 153.239f;
    rec.sensors.tankPct = 78.04f; rec.sensors.tankValid = true;
    rec.pump = true; rec.valve = true;
    char buf[512];
    size_t n = payloads::buildTelemetry(buf, sizeof(buf), id, rec, false);
    CHECK(n > 0 && n == std::strlen(buf));
    CHECK_STR(buf, "{\"v\":1,\"device_id\":\"esp32-ab12cd34\",\"farm_id\":\"farm-1\",\"zone_id\":\"zone-1\","
                   "\"ts\":1794400000,\"seq\":7,\"soil_moisture\":41.3,\"temperature\":null,\"humidity\":55.0,"
                   "\"light\":21000,\"rain\":false,\"rain_level\":3,\"flow_lpm\":7.85,\"total_litres\":153.24,"
                   "\"tank_level\":78.0,\"pump\":true,\"valve\":true,\"buffered\":false,\"sim\":false}");
    CHECK(n < MQTT_BUFFER_SIZE - 80);                             // fits the MQTT buffer with topic overhead
    CHECK(payloads::buildTelemetry(buf, 64, id, rec, false) == 0);  // too small: reported, not truncated

    payloads::SensorHealth health = {true, false, true, true, true, true};
    CHECK(payloads::buildStatus(buf, sizeof(buf), id, true, "1.0.0", "192.168.1.50", -61, 3600, health, false,
                                false, true, 1794400000UL) > 0);
    CHECK(std::strstr(buf, "\"state\":\"online\"") && std::strstr(buf, "\"dht\":\"fault\""));
    CHECK(std::strstr(buf, "\"mode\":\"cloud\"") && std::strstr(buf, "\"rssi\":-61"));
    CHECK(payloads::buildStatus(buf, sizeof(buf), id, false, "", "", 0, 0, health, false, false, false, 0) > 0);
    CHECK_STR(buf, "{\"device_id\":\"esp32-ab12cd34\",\"state\":\"offline\"}");   // Last-Will payload

    CHECK(payloads::buildAck(buf, sizeof(buf), id, "cmd-1", "accepted", nullptr, -1.0f, -1, 1794400001UL) > 0);
    CHECK_STR(buf, "{\"command_id\":\"cmd-1\",\"device_id\":\"esp32-ab12cd34\",\"status\":\"accepted\",\"ts\":1794400001}");
    CHECK(payloads::buildAck(buf, sizeof(buf), id, "cmd-1", "completed", "dry_run", 3.456f, 42, 1794400050UL) > 0);
    CHECK(std::strstr(buf, "\"reason\":\"dry_run\"") && std::strstr(buf, "\"litres\":3.46") &&
          std::strstr(buf, "\"duration_s\":42"));

    CHECK(payloads::buildAlert(buf, sizeof(buf), id, "TANK_LOW", "critical", "Tank below minimum", true, 9.5f,
                               -1.0f, -1, 1794400002UL) > 0);
    CHECK(std::strstr(buf, "\"code\":\"TANK_LOW\"") && std::strstr(buf, "\"value\":9.50"));
    CHECK(std::strstr(buf, "litres") == nullptr);
}

static void test_calibration() {
    cal::TwoPoint soil = {SOIL_RAW_DRY, SOIL_RAW_WET};          // capacitive probe: lower raw = wetter
    CHECK_NEAR(cal::twoPointPercent(SOIL_RAW_DRY, soil), 0.0, 1e-4);
    CHECK_NEAR(cal::twoPointPercent(SOIL_RAW_WET, soil), 100.0, 1e-4);
    CHECK_NEAR(cal::twoPointPercent((SOIL_RAW_DRY + SOIL_RAW_WET) / 2, soil), 50.0, 0.1);
    CHECK_NEAR(cal::twoPointPercent(4000, soil), 0.0, 1e-4);    // clamped
    CHECK_NEAR(cal::twoPointPercent(500, soil), 100.0, 1e-4);
    cal::TwoPoint rising = {500, 2500};                           // sensor with the opposite polarity
    CHECK_NEAR(cal::twoPointPercent(1500, rising), 50.0, 1e-4);
    cal::TwoPoint broken = {1000, 1000};
    CHECK_NEAR(cal::twoPointPercent(1000, broken), 0.0, 1e-4);  // no division by zero
    CHECK(cal::analogPlausible(2000, soil));
    CHECK(!cal::analogPlausible(0, soil));                        // shorted to ground / unplugged
    CHECK(!cal::analogPlausible(4095, soil));                     // floating / shorted to 3.3 V

    CHECK(cal::rainState(35, false, RAIN_ON_PCT, RAIN_OFF_PCT));
    CHECK(cal::rainState(20, true, RAIN_ON_PCT, RAIN_OFF_PCT));   // hysteresis keeps the state
    CHECK(!cal::rainState(20, false, RAIN_ON_PCT, RAIN_OFF_PCT));
    CHECK(!cal::rainState(10, true, RAIN_ON_PCT, RAIN_OFF_PCT));

    CHECK_NEAR(cal::pulsesToLitres(450, FLOW_PULSES_PER_LITRE), 1.0, 1e-5);
    CHECK_NEAR(cal::pulsesToLpm(60, 1000, FLOW_PULSES_PER_LITRE), 8.0, 1e-4);   // 60 Hz = 8 L/min (f = 7.5 Q)
    CHECK_NEAR(cal::pulsesToLpm(60, 0, FLOW_PULSES_PER_LITRE), 0.0, 1e-6);

    CHECK_NEAR(cal::echoToDistanceCm(5831), 100.0, 0.1);        // 100 cm round trip at 343 m/s
    CHECK_NEAR(cal::tankLevelPercent(100, 100, 20), 0.0, 1e-4);
    CHECK_NEAR(cal::tankLevelPercent(20, 100, 20), 100.0, 1e-4);
    CHECK_NEAR(cal::tankLevelPercent(60, 100, 20), 50.0, 1e-4);
    CHECK_NEAR(cal::tankLevelPercent(150, 100, 20), 0.0, 1e-4);
    CHECK(cal::tankDistancePlausible(60, 100, 20));
    CHECK(!cal::tankDistancePlausible(0.0f, 100, 20));            // echo timeout
    CHECK(!cal::tankDistancePlausible(400, 100, 20));             // echo from somewhere else
    CHECK(cal::temperaturePlausible(25) && !cal::temperaturePlausible(NAN) && !cal::temperaturePlausible(120));
    CHECK(cal::humidityPlausible(55) && !cal::humidityPlausible(-1) && !cal::humidityPlausible(NAN));
}

static void test_filters_and_ring_buffer() {
    MedianFilter<5> median;
    CHECK(!median.ready());
    float samples[] = {40, 41, 900, 40, 42};                      // one spike
    for (float s : samples) median.add(s);
    CHECK_NEAR(median.value(), 41.0, 1e-5);
    median.add(43); median.add(44);                               // window slides
    CHECK_NEAR(median.value(), 43.0, 1e-5);
    MedianFilter<5> even; even.add(10); even.add(20);
    CHECK_NEAR(even.value(), 15.0, 1e-5);

    EmaFilter ema(0.5f);
    CHECK_NEAR(ema.add(10), 10.0, 1e-5);                          // seeded with the first sample
    CHECK_NEAR(ema.add(20), 15.0, 1e-5);
    CHECK_NEAR(ema.add(20), 17.5, 1e-5);

    RingBuffer<int, 3> ring;
    int out = 0;
    CHECK(ring.empty() && !ring.pop(out));
    CHECK(ring.push(1) && ring.push(2) && ring.push(3));
    CHECK(ring.full());
    CHECK(!ring.push(4));                                         // oldest entry dropped
    CHECK(ring.size() == 3 && ring.droppedCount() == 1);
    CHECK(ring.peek(out) && out == 2);
    CHECK(ring.pop(out) && out == 2); CHECK(ring.pop(out) && out == 3); CHECK(ring.pop(out) && out == 4);
    CHECK(ring.empty());
    for (int i = 0; i < 10; ++i) ring.push(i);
    CHECK(ring.pop(out) && out == 7);                             // newest three survive
}

int main() {
    RUN(test_json_writer);
    RUN(test_json_reader);
    RUN(test_command_parser);
    RUN(test_payload_builders);
    RUN(test_calibration);
    RUN(test_filters_and_ring_buffer);
    return summary("codec_calibration");
}
