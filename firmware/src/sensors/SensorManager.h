// Owns all sensors, samples them on their own schedules and exposes one consistent snapshot.
#pragma once
#include <Arduino.h>

#include "config.h"
#include "../communication/Payloads.h"
#include "../core/Types.h"
#include "Sensors.h"

namespace si {

class SensorManager {
public:
    SensorManager();
    void begin();
    /// Call every loop iteration; samples only what is due.
    void update(uint32_t nowMs);
    const SensorSnapshot& snapshot() const { return snapshot_; }
    payloads::SensorHealth health() const;

    SoilMoistureSensor soil;
    RainSensor rain;
    DhtSensor dht;
    LightSensor light;
    FlowSensor flow;
    TankLevelSensor tank;

private:
    SensorSnapshot snapshot_;
    uint32_t lastFastMs_ = 0;
    uint32_t lastSlowMs_ = 0;
    bool first_ = true;
};

}  // namespace si
