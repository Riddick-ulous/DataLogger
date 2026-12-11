#pragma once

#include "core/runtime/host.hpp"

namespace vclp::capture {

// Independent SPSC handoff behind the Store receiver. Submit a complete
// commit or count its loss without waiting for a writer.
class CommittedQueue {
public:
    CommittedQueue(std::uint32_t depth, std::size_t capacity)
        : queue_(depth, capacity) {}

    bool submit(std::span<const runtime::Output> values,
                const runtime::CommitIdentity& identity) noexcept {
        auto capture_identity = identity;
        capture_identity.capture_dropped_before = pending_;
        std::uint32_t occupancy = 0;
        if (queue_.submit(values, capture_identity, &occupancy)) {
            if (occupancy > high_water_) high_water_ = occupancy;
            pending_ = 0;
            return true;
        }
        if (pending_ != UINT32_MAX) ++pending_;
        // Only the producer writes this counter.
        auto count = rejected_.load(std::memory_order_relaxed);
        if (count != UINT32_MAX) rejected_.store(count + 1, std::memory_order_relaxed);
        return false;
    }

    template<class Receive>
    bool receive(Receive&& receive) {
        return queue_.consume_commit(std::forward<Receive>(receive));
    }

    // Call only after the producer is quiescent and the consumer drained.
    std::uint32_t terminal_loss_after_drain() const noexcept { return pending_; }

    // Producer-sampled occupancy, including the slot being consumed.
    std::uint32_t high_water_after_drain() const noexcept { return high_water_; }

    std::uint32_t rejected() const noexcept {
        return rejected_.load(std::memory_order_relaxed);
    }

private:
    runtime::BatchRing queue_;
    std::uint32_t pending_ = 0;
    std::uint32_t high_water_ = 0;
    std::atomic<std::uint32_t> rejected_{0};
};

} // namespace vclp::capture
