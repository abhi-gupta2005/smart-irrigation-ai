#include "Sensors.h"

#include <Wire.h>

#include "config.h"

namespace si {

static int readAveraged(uint8_t pin, uint8_t samples) {
    long sum = 0;
    for (uint8_t i = 0; i < samples; ++i) sum += analogRead(pin);
    return static_cast<int>(sum / samples);
}

// ------------------------------------------------------------------ soil moisture
void SoilMoistureSensor::begin() {
    pinMode(pin_, INPUT);
    analogSetPinAttenuation(pin_, ADC_11db);  // full 0-3.3 V range
}

void SoilMoistureSensor::sample() {
    raw_ = readAveraged(pin_, 16);
    valid_ = cal::analogPlausible(raw_, cal_);
    if (!valid_) return;
    median_.add(static_cast<float>(raw_));
    percent_ = ema_.add(cal::twoPointPercent(static_cast<int>(median_.value()), cal_));
}

// ------------------------------------------------------------------ rain
void RainSensor::begin() {
    pinMode(powerPin_, OUTPUT);
    digitalWrite(powerPin_, LOW);
    pinMode(pin_, INPUT);
    analogSetPinAttenuation(pin_, ADC_11db);
}

void RainSensor::sample() {
    digitalWrite(powerPin_, HIGH);
    delay(10);  // let the divider settle
    raw_ = readAveraged(pin_, 8);
    digitalWrite(powerPin_, LOW);
    valid_ = raw_ > 30;  // 0 = output shorted to ground / board unpowered
    if (!valid_) return;
    wetness_ = cal::twoPointPercent(raw_, cal_);
    raining_ = cal::rainState(wetness_, raining_, RAIN_ON_PCT, RAIN_OFF_PCT);
}

// ------------------------------------------------------------------ DHT22
void DhtSensor::sample() {
    float t = dht_.readTemperature();
    float h = dht_.readHumidity();
    if (cal::temperaturePlausible(t) && cal::humidityPlausible(h)) {
        temperature_ = t;
        humidity_ = h;
        failures_ = 0;
        everRead_ = true;
    } else if (failures_ < kMaxFailures) {
        ++failures_;
    }
}

// ------------------------------------------------------------------ BH1750
void LightSensor::begin(uint8_t sda, uint8_t scl) {
    Wire.begin(sda, scl);
    started_ = meter_.begin(BH1750::CONTINUOUS_HIGH_RES_MODE, 0x23, &Wire);
}

void LightSensor::sample() {
    if (!started_) {  // sensor may have been plugged in later: retry
        started_ = meter_.begin(BH1750::CONTINUOUS_HIGH_RES_MODE, 0x23, &Wire);
        valid_ = false;
        return;
    }
    float lux = meter_.readLightLevel();
    valid_ = lux >= 0.0f;  // the library returns a negative value on a bus error
    if (valid_) lux_ = lux;
    else started_ = false;
}

// ------------------------------------------------------------------ flow
volatile uint32_t FlowSensor::pulseCount_ = 0;

void IRAM_ATTR FlowSensor::onPulse() { pulseCount_ = pulseCount_ + 1; }

void FlowSensor::begin() {
    pinMode(pin_, INPUT);  // level-shifted by the external divider
    attachInterrupt(digitalPinToInterrupt(pin_), onPulse, RISING);
    lastSampleMs_ = millis();
}

void FlowSensor::sample(uint32_t nowMs) {
    noInterrupts();
    uint32_t count = pulseCount_;
    interrupts();
    uint32_t pulses = count - lastCount_;          // wrap-safe
    uint32_t windowMs = nowMs - lastSampleMs_;
    lastCount_ = count;
    lastSampleMs_ = nowMs;
    lpm_ = cal::pulsesToLpm(pulses, windowMs, pulsesPerLitre_);
    totalLitres_ += cal::pulsesToLitres(pulses, pulsesPerLitre_);
}

// ------------------------------------------------------------------ tank level
void TankLevelSensor::begin() {
    pinMode(trig_, OUTPUT);
    digitalWrite(trig_, LOW);
    pinMode(echo_, INPUT);
    if (floatInstalled_) pinMode(floatPin_, INPUT_PULLUP);
}

void TankLevelSensor::sample() {
    if (floatInstalled_) floatLow_ = digitalRead(floatPin_) == LOW;  // switch closes to GND when empty

    digitalWrite(trig_, LOW);
    delayMicroseconds(3);
    digitalWrite(trig_, HIGH);
    delayMicroseconds(10);
    digitalWrite(trig_, LOW);
    unsigned long echo = pulseIn(echo_, HIGH, 30000UL);  // 30 ms timeout ~ 5 m
    float distance = cal::echoToDistanceCm(static_cast<uint32_t>(echo));
    if (echo == 0 || !cal::tankDistancePlausible(distance, emptyCm_, fullCm_)) {
        if (failures_ < 5) ++failures_;
        if (failures_ >= 5) valid_ = false;  // five bad echoes in a row = sensor fault
        return;
    }
    failures_ = 0;
    median_.add(distance);
    distance_ = median_.value();
    percent_ = cal::tankLevelPercent(distance_, emptyCm_, fullCm_);
    valid_ = true;
}

}  // namespace si
