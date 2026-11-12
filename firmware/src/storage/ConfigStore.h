// Persistent settings in the ESP32's NVS flash (Preferences): cloud-adjustable limits, sensor
// calibration and the emergency-stop latch. They survive resets and power cuts, so the local
// safety rules keep the user's limits even if the device boots without any network.
#pragma once
#include <Arduino.h>
#include <Preferences.h>

#include "../core/Types.h"
#include "../sensors/Calibration.h"

namespace si {

struct CalibrationData {
    cal::TwoPoint soil;
    float tankEmptyCm;
    float tankFullCm;
    float flowPulsesPerLitre;
};

class ConfigStore {
public:
    void begin();
    Limits loadLimits();
    void saveLimits(const Limits& limits);
    CalibrationData loadCalibration();
    void saveCalibration(const CalibrationData& data);
    bool loadEstop();
    void saveEstop(bool latched);
    uint32_t bootCount() const { return bootCount_; }

private:
    Preferences prefs_;
    uint32_t bootCount_ = 0;
};

}  // namespace si
