#include "Calibration.h"

#include <math.h>

namespace si {
namespace cal {

static float clampPct(float v) { return v < 0.0f ? 0.0f : (v > 100.0f ? 100.0f : v); }

float twoPointPercent(int raw, const TwoPoint& c) {
    if (c.rawDry == c.rawWet) return 0.0f;
    return clampPct(static_cast<float>(raw - c.rawDry) * 100.0f / static_cast<float>(c.rawWet - c.rawDry));
}

bool analogPlausible(int raw, const TwoPoint& c, int margin) {
    int lo = c.rawDry < c.rawWet ? c.rawDry : c.rawWet;
    int hi = c.rawDry < c.rawWet ? c.rawWet : c.rawDry;
    return raw >= lo - margin && raw <= hi + margin && raw > 30 && raw < 4080;
}

bool rainState(float wetnessPct, bool previous, float onPct, float offPct) {
    if (wetnessPct >= onPct) return true;
    if (wetnessPct <= offPct) return false;
    return previous;
}

float pulsesToLitres(uint32_t pulses, float pulsesPerLitre) {
    return pulsesPerLitre > 0.0f ? static_cast<float>(pulses) / pulsesPerLitre : 0.0f;
}

float pulsesToLpm(uint32_t pulses, uint32_t windowMs, float pulsesPerLitre) {
    if (windowMs == 0 || pulsesPerLitre <= 0.0f) return 0.0f;
    return pulsesToLitres(pulses, pulsesPerLitre) * 60000.0f / static_cast<float>(windowMs);
}

float echoToDistanceCm(uint32_t echoMicros) {
    return static_cast<float>(echoMicros) * 0.0343f / 2.0f;
}

float tankLevelPercent(float distanceCm, float emptyDistanceCm, float fullDistanceCm) {
    if (emptyDistanceCm <= fullDistanceCm) return 0.0f;
    return clampPct((emptyDistanceCm - distanceCm) * 100.0f / (emptyDistanceCm - fullDistanceCm));
}

bool tankDistancePlausible(float distanceCm, float emptyDistanceCm, float fullDistanceCm) {
    const float tolerance = 0.15f * (emptyDistanceCm - fullDistanceCm) + 2.0f;
    return distanceCm > 1.0f && distanceCm >= fullDistanceCm - tolerance &&
           distanceCm <= emptyDistanceCm + tolerance;
}

bool temperaturePlausible(float c) { return !isnan(c) && c >= -40.0f && c <= 80.0f; }
bool humidityPlausible(float pct) { return !isnan(pct) && pct >= 0.0f && pct <= 100.0f; }

}  // namespace cal
}  // namespace si
