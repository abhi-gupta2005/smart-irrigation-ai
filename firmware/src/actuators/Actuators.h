// Pump and solenoid-valve outputs.
//
// Electrical fail-safe: each output drives a logic-level N-MOSFET (low-side switch) whose gate has
// a 10 k pull-down, so the load is OFF while the ESP32 is in reset, booting or unpowered. In code
// the OFF level is written BEFORE the pin becomes an output to avoid any start-up glitch.
#pragma once
#include <Arduino.h>

namespace si {

class DigitalOutput {
public:
    DigitalOutput(uint8_t pin, bool activeHigh) : pin_(pin), activeHigh_(activeHigh) {}
    void begin() {
        digitalWrite(pin_, activeHigh_ ? LOW : HIGH);
        pinMode(pin_, OUTPUT);
        digitalWrite(pin_, activeHigh_ ? LOW : HIGH);
        on_ = false;
    }
    void set(bool on) {
        digitalWrite(pin_, (on == activeHigh_) ? HIGH : LOW);
        on_ = on;
    }
    bool isOn() const { return on_; }

private:
    uint8_t pin_;
    bool activeHigh_;
    bool on_ = false;
};

class PumpController {
public:
    PumpController(uint8_t pin, bool activeHigh) : out_(pin, activeHigh) {}
    void begin() { out_.begin(); }
    void on() { out_.set(true); }
    void off() { out_.set(false); }
    bool isOn() const { return out_.isOn(); }

private:
    DigitalOutput out_;
};

class ValveController {
public:
    static const uint8_t kMaxValves = 4;
    ValveController(const uint8_t* pins, uint8_t count, bool activeHigh);
    void begin();
    uint8_t count() const { return count_; }
    bool open(uint8_t index);
    void close(uint8_t index);
    void closeAll();
    bool isOpen(uint8_t index) const;
    bool anyOpen() const;

private:
    DigitalOutput* valves_[kMaxValves] = {nullptr};
    DigitalOutput storage_[kMaxValves];
    uint8_t count_;
};

}  // namespace si
