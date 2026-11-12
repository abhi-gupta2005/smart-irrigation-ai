// Fixed-capacity FIFO that overwrites the oldest entry when full. Header-only, no heap.
// Used for the offline telemetry buffer and the pending-acknowledgement queue.
#pragma once
#include <stddef.h>

namespace si {

template <typename T, size_t N>
class RingBuffer {
public:
    /// Adds an item. Returns false when the oldest item had to be dropped to make room.
    bool push(const T& item) {
        bool dropped = false;
        if (count_ == N) {
            tail_ = (tail_ + 1) % N;
            --count_;
            ++dropped_;
            dropped = true;
        }
        items_[head_] = item;
        head_ = (head_ + 1) % N;
        ++count_;
        return !dropped;
    }
    /// Oldest item without removing it.
    bool peek(T& out) const {
        if (count_ == 0) return false;
        out = items_[tail_];
        return true;
    }
    bool pop(T& out) {
        if (!peek(out)) return false;
        tail_ = (tail_ + 1) % N;
        --count_;
        return true;
    }
    void drop() { T tmp; pop(tmp); }
    size_t size() const { return count_; }
    size_t capacity() const { return N; }
    bool empty() const { return count_ == 0; }
    bool full() const { return count_ == N; }
    unsigned long droppedCount() const { return dropped_; }
    void clear() { head_ = tail_ = count_ = 0; }

private:
    T items_[N];
    size_t head_ = 0;
    size_t tail_ = 0;
    size_t count_ = 0;
    unsigned long dropped_ = 0;
};

}  // namespace si
