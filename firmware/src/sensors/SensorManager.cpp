#include "SensorManager.h"

namespace si {

SensorManager::SensorManager()
    : soil(PIN_SOIL_MOISTURE, cal::TwoPoint{SOIL_RAW_DRY, SOIL_RAW_WET}),
      rain(PIN_RAIN_ANALOG, PIN_RAIN_POWER, cal::TwoPoint{RAIN_RAW_DRY, RAIN_RAW_WET}),
      dht(PIN_DHT),
      flow(PIN_FLOW_SENSOR, FLOW_PULSES_PER_LITRE),
      tank(PIN_TANK_TRIG, PIN_TANK_ECHO, PIN_TANK_FLOAT, TANK_FLOAT_INSTALLED, TANK_EMPTY_DISTANCE_CM,
           TANK_FULL_DISTANCE_CM) {}

void SensorManager::begin() {
    soil.begin();
    rain.begin();
    dht.begin();
    light.begin(PIN_I2C_SDA, PIN_I2C_SCL);
    flow.begin();
    tank.begin();
}

void SensorManager::update(uint32_t nowMs) {
    if (first_ || nowMs - lastFastMs_ >= SENSOR_FAST_INTERVAL_MS) {
        lastFastMs_ = nowMs;
        soil.sample();
        rain.sample();
        tank.sample();
        flow.sample(nowMs);
        snapshot_.soilPct = soil.percent();           snapshot_.soilValid = soil.valid();
        snapshot_.rainLevelPct = rain.wetnessPercent(); snapshot_.rainValid = rain.valid();
        snapshot_.rain = rain.raining();
        snapshot_.tankPct = tank.percent();           snapshot_.tankValid = tank.valid();
        snapshot_.tankFloatLow = tank.floatLow();
        snapshot_.flowLpm = flow.litresPerMinute();   snapshot_.flowValid = true;
        snapshot_.totalLitres = flow.totalLitres();
        snapshot_.sampledAtMs = nowMs;
    }
    if (first_ || nowMs - lastSlowMs_ >= SENSOR_SLOW_INTERVAL_MS) {
        lastSlowMs_ = nowMs;
        dht.sample();
        light.sample();
        snapshot_.temperatureC = dht.temperatureC();  snapshot_.temperatureValid = dht.valid();
        snapshot_.humidityPct = dht.humidityPct();    snapshot_.humidityValid = dht.valid();
        snapshot_.lightLux = light.lux();             snapshot_.lightValid = light.valid();
    }
    first_ = false;
}

payloads::SensorHealth SensorManager::health() const {
    payloads::SensorHealth h;
    h.soil = soil.valid();
    h.dht = dht.valid();
    h.bh1750 = light.valid();
    h.rain = rain.valid();
    h.flow = true;  // a pulse counter cannot report its own failure; dry-run / leak rules cover it
    h.tank = tank.valid();
    return h;
}

}  // namespace si
