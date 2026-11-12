#include "Actuators.h"

namespace si {

ValveController::ValveController(const uint8_t* pins, uint8_t count, bool activeHigh)
    : storage_{DigitalOutput(pins[0], activeHigh), DigitalOutput(count > 1 ? pins[1] : pins[0], activeHigh),
               DigitalOutput(count > 2 ? pins[2] : pins[0], activeHigh),
               DigitalOutput(count > 3 ? pins[3] : pins[0], activeHigh)},
      count_(count > kMaxValves ? kMaxValves : count) {
    for (uint8_t i = 0; i < count_; ++i) valves_[i] = &storage_[i];
}

void ValveController::begin() {
    for (uint8_t i = 0; i < count_; ++i) valves_[i]->begin();
}

bool ValveController::open(uint8_t index) {
    if (index >= count_) return false;
    valves_[index]->set(true);
    return true;
}

void ValveController::close(uint8_t index) {
    if (index < count_) valves_[index]->set(false);
}

void ValveController::closeAll() {
    for (uint8_t i = 0; i < count_; ++i) valves_[i]->set(false);
}

bool ValveController::isOpen(uint8_t index) const { return index < count_ && valves_[index]->isOn(); }

bool ValveController::anyOpen() const {
    for (uint8_t i = 0; i < count_; ++i)
        if (valves_[i]->isOn()) return true;
    return false;
}

}  // namespace si
