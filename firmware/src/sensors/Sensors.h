// Sensor drivers (hardware access). Each driver converts its raw signal with the pure functions
// in Calibration.h and reports a validity flag instead of a magic error value.
#pragma once
#include <Arduino.h>
#include <BH1750.h>
#include <DHT.h>

#include "Calibration.h"
#include "Filter.h"

namespace si {

/// Capacitive soil-moisture probe on an ADC1 pin.
class SoilMoistureSensor {
public:
    SoilMoistureSensor(uint8_t pin, cal::TwoPoint calibration) : pin_(pin), cal_(calibration), ema_(0.3f) {}
    void begin();
    void sample();
    bool valid() const { return valid_; }
    float percent() const { return percent_; }
    int raw() const { return raw_; }
    void setCalibration(cal::TwoPoint c) { cal_ = c; median_.reset(); ema_.reset(); }
    cal::TwoPoint calibration() const { return cal_; }

private:
    uint8_t pin_;
    cal::TwoPoint cal_;
    MedianFilter<5> median_;
    EmaFilter ema_;
    int raw_ = 0;
    float percent_ = 0;
    bool valid_ = false;
};

/// Resistive rain board. Powered only while sampling to slow down electrode corrosion.
class RainSensor {
public:
    RainSensor(uint8_t analogPin, uint8_t powerPin, cal::TwoPoint calibration)
        : pin_(analogPin), powerPin_(powerPin), cal_(calibration) {}
    void begin();
    void sample();
    bool valid() const { return valid_; }
    bool raining() const { return raining_; }
    float wetnessPercent() const { return wetness_; }
    int raw() const { return raw_; }

private:
    uint8_t pin_, powerPin_;
    cal::TwoPoint cal_;
    int raw_ = 0;
    float wetness_ = 0;
    bool raining_ = false;
    bool valid_ = false;
};

/// DHT22 temperature / humidity (read at most every 2 s).
class DhtSensor {
public:
    explicit DhtSensor(uint8_t pin) : dht_(pin, DHT22) {}
    void begin() { dht_.begin(); }
    void sample();
    bool valid() const { return failures_ < kMaxFailures && everRead_; }
    float temperatureC() const { return temperature_; }
    float humidityPct() const { return humidity_; }

private:
    static const uint8_t kMaxFailures = 3;  // tolerate occasional checksum errors
    DHT dht_;
    float temperature_ = 0, humidity_ = 0;
    uint8_t failures_ = kMaxFailures;
    bool everRead_ = false;
};

/// BH1750 ambient-light sensor on I2C.
class LightSensor {
public:
    void begin(uint8_t sda, uint8_t scl);
    void sample();
    bool valid() const { return valid_; }
    float lux() const { return lux_; }

private:
    BH1750 meter_{0x23};
    bool started_ = false;
    bool valid_ = false;
    float lux_ = 0;
};

/// YF-S201 hall-effect flow sensor (pulse output, counted in an interrupt).
class FlowSensor {
public:
    FlowSensor(uint8_t pin, float pulsesPerLitre) : pin_(pin), pulsesPerLitre_(pulsesPerLitre) {}
    void begin();
    void sample(uint32_t nowMs);
    float litresPerMinute() const { return lpm_; }
    float totalLitres() const { return totalLitres_; }
    void setPulsesPerLitre(float ppl) { if (ppl > 0) pulsesPerLitre_ = ppl; }
    float pulsesPerLitre() const { return pulsesPerLitre_; }

private:
    static void IRAM_ATTR onPulse();
    static volatile uint32_t pulseCount_;
    uint8_t pin_;
    float pulsesPerLitre_;
    uint32_t lastCount_ = 0;
    uint32_t lastSampleMs_ = 0;
    float lpm_ = 0;
    float totalLitres_ = 0;
};

/// Ultrasonic tank-level sensor (HC-SR04 / JSN-SR04T) plus an optional float switch.
class TankLevelSensor {
public:
    TankLevelSensor(uint8_t trigPin, uint8_t echoPin, uint8_t floatPin, bool floatInstalled,
                    float emptyCm, float fullCm)
        : trig_(trigPin), echo_(echoPin), floatPin_(floatPin), floatInstalled_(floatInstalled),
          emptyCm_(emptyCm), fullCm_(fullCm) {}
    void begin();
    void sample();
    bool valid() const { return valid_; }
    float percent() const { return percent_; }
    float distanceCm() const { return distance_; }
    bool floatLow() const { return floatLow_; }
    void setGeometry(float emptyCm, float fullCm) { emptyCm_ = emptyCm; fullCm_ = fullCm; median_.reset(); }
    float emptyCm() const { return emptyCm_; }
    float fullCm() const { return fullCm_; }

private:
    uint8_t trig_, echo_, floatPin_;
    bool floatInstalled_;
    float emptyCm_, fullCm_;
    MedianFilter<5> median_;
    float distance_ = 0, percent_ = 0;
    uint8_t failures_ = 0;
    bool valid_ = false;
    bool floatLow_ = false;
};

}  // namespace si
