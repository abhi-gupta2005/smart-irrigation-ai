// Signal filters for noisy analog sensors. Header-only, no Arduino dependency.
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace si {

/// Median of the last N samples: removes spikes (ADC glitches, ultrasonic echoes off the tank wall).
template <size_t N>
class MedianFilter {
public:
    void add(float value) {
        samples_[head_] = value;
        head_ = (head_ + 1) % N;
        if (count_ < N) ++count_;
    }
    bool ready() const { return count_ > 0; }
    size_t count() const { return count_; }
    void reset() { count_ = 0; head_ = 0; }
    float value() const {
        float sorted[N];
        for (size_t i = 0; i < count_; ++i) sorted[i] = samples_[i];
        for (size_t i = 1; i < count_; ++i) {  // insertion sort: N is small
            float key = sorted[i];
            size_t j = i;
            while (j > 0 && sorted[j - 1] > key) { sorted[j] = sorted[j - 1]; --j; }
            sorted[j] = key;
        }
        if (count_ == 0) return 0.0f;
        return (count_ % 2) ? sorted[count_ / 2] : (sorted[count_ / 2 - 1] + sorted[count_ / 2]) / 2.0f;
    }

private:
    float samples_[N] = {0};
    size_t head_ = 0;
    size_t count_ = 0;
};

/// Exponential moving average: y += alpha * (x - y). Smooths slow signals (soil moisture).
class EmaFilter {
public:
    explicit EmaFilter(float alpha) : alpha_(alpha) {}
    float add(float value) {
        if (!seeded_) { value_ = value; seeded_ = true; }
        else value_ += alpha_ * (value - value_);
        return value_;
    }
    bool ready() const { return seeded_; }
    float value() const { return value_; }
    void reset() { seeded_ = false; }

private:
    float alpha_;
    float value_ = 0;
    bool seeded_ = false;
};

}  // namespace si
