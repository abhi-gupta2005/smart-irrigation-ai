// Raw reading -> engineering unit conversions. Pure functions, unit-tested on the host.
// Calibration procedures: docs/hardware/SENSOR_CALIBRATION.md
#pragma once
#include <stdint.h>

namespace si {
namespace cal {

struct TwoPoint {
    int rawDry;   // raw value at 0 %
    int rawWet;   // raw value at 100 %
};

/// Linear two-point calibration to 0..100 %. Works for both sensor polarities
/// (capacitive soil probes read LOWER when wet).
float twoPointPercent(int raw, const TwoPoint& c);

/// A reading far outside the calibrated span means the probe is unplugged or shorted.
bool analogPlausible(int raw, const TwoPoint& c, int margin = 400);

/// Rain decision with hysteresis so a drying sensor does not flicker.
bool rainState(float wetnessPct, bool previous, float onPct, float offPct);

/// YF-S201: pulses -> litres and pulses in a time window -> litres per minute.
float pulsesToLitres(uint32_t pulses, float pulsesPerLitre);
float pulsesToLpm(uint32_t pulses, uint32_t windowMs, float pulsesPerLitre);

/// Ultrasonic echo time (microseconds, round trip) -> distance in cm (speed of sound at ~25 degC).
float echoToDistanceCm(uint32_t echoMicros);

/// Distance from the sensor to the water surface -> fill level 0..100 %.
float tankLevelPercent(float distanceCm, float emptyDistanceCm, float fullDistanceCm);

/// Echo distances outside the tank geometry (+ tolerance) are measurement errors.
bool tankDistancePlausible(float distanceCm, float emptyDistanceCm, float fullDistanceCm);

bool temperaturePlausible(float c);   // DHT22 range -40..80 degC
bool humidityPlausible(float pct);    // 0..100 %

}  // namespace cal
}  // namespace si
