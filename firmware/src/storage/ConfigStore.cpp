#include "ConfigStore.h"

#include "config.h"
#include "../safety/SafetyRules.h"

namespace si {

static const char* kNamespace = "si-config";

void ConfigStore::begin() {
    prefs_.begin(kNamespace, false);
    bootCount_ = prefs_.getUInt("boots", 0) + 1;
    prefs_.putUInt("boots", bootCount_);
}

Limits ConfigStore::loadLimits() {
    Limits l;
    l.maxDurationS = prefs_.getUInt("maxDur", DEFAULT_MAX_DURATION_S);
    l.maxLitres = prefs_.getFloat("maxLit", DEFAULT_MAX_LITRES);
    l.minTankPct = prefs_.getFloat("minTank", DEFAULT_MIN_TANK_PCT);
    l.moistureMinPct = prefs_.getFloat("moistMin", DEFAULT_MOISTURE_MIN_PCT);
    l.moistureTargetPct = prefs_.getFloat("moistTgt", DEFAULT_MOISTURE_TARGET_PCT);
    l.minIntervalMin = prefs_.getUInt("minIntv", DEFAULT_MIN_INTERVAL_MIN);
    // Stored values are still subject to the hard limits (e.g. after a firmware update lowered them).
    if (l.maxDurationS > HARD_MAX_DURATION_S) l.maxDurationS = HARD_MAX_DURATION_S;
    if (l.maxLitres > HARD_MAX_LITRES) l.maxLitres = HARD_MAX_LITRES;
    return l;
}

void ConfigStore::saveLimits(const Limits& l) {
    prefs_.putUInt("maxDur", l.maxDurationS);
    prefs_.putFloat("maxLit", l.maxLitres);
    prefs_.putFloat("minTank", l.minTankPct);
    prefs_.putFloat("moistMin", l.moistureMinPct);
    prefs_.putFloat("moistTgt", l.moistureTargetPct);
    prefs_.putUInt("minIntv", l.minIntervalMin);
}

CalibrationData ConfigStore::loadCalibration() {
    CalibrationData c;
    c.soil.rawDry = prefs_.getInt("soilDry", SOIL_RAW_DRY);
    c.soil.rawWet = prefs_.getInt("soilWet", SOIL_RAW_WET);
    c.tankEmptyCm = prefs_.getFloat("tankEmpty", TANK_EMPTY_DISTANCE_CM);
    c.tankFullCm = prefs_.getFloat("tankFull", TANK_FULL_DISTANCE_CM);
    c.flowPulsesPerLitre = prefs_.getFloat("flowPpl", FLOW_PULSES_PER_LITRE);
    return c;
}

void ConfigStore::saveCalibration(const CalibrationData& c) {
    prefs_.putInt("soilDry", c.soil.rawDry);
    prefs_.putInt("soilWet", c.soil.rawWet);
    prefs_.putFloat("tankEmpty", c.tankEmptyCm);
    prefs_.putFloat("tankFull", c.tankFullCm);
    prefs_.putFloat("flowPpl", c.flowPulsesPerLitre);
}

bool ConfigStore::loadEstop() { return prefs_.getBool("estop", false); }

void ConfigStore::saveEstop(bool latched) { prefs_.putBool("estop", latched); }

}  // namespace si
