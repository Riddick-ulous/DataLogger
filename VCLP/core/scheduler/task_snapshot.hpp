#pragma once

#include "core/signal_store/store.hpp"

#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <utility>
#include <vector>

namespace vclp::scheduler {

// Host-local task input view. Deployment supplies the subscribed slot list
// and generation. Each slot is coherent by itself.
class TaskSnapshot {
public:
    TaskSnapshot(const signal_store::Store& store, std::uint32_t generation,
                 std::vector<std::uint16_t> slots)
        : store_(store), generation_(generation), slots_(std::move(slots)),
          values_(slots_.size()) {
        std::sort(slots_.begin(), slots_.end());
        if ((!slots_.empty() && slots_.back() >= store_.size()) ||
            std::adjacent_find(slots_.begin(), slots_.end()) != slots_.end())
            throw std::invalid_argument("invalid snapshot subscription");
    }

    bool select(std::uint16_t slot, const std::optional<signal_store::Replacement>& replacement) noexcept {
        if (active_ || !std::binary_search(slots_.begin(), slots_.end(), slot)) return false;
        selected_slot_ = slot;
        replacement_ = replacement;
        return true;
    }

    void begin(std::uint64_t now_ns = 0) noexcept {
        for (std::size_t i = 0; i < slots_.size(); ++i) {
            signal_store::Value value;
            if (store_.read(slots_[i], value) && value.generation == generation_) {
                if (replacement_ && slots_[i] == selected_slot_) {
                    auto candidate = *replacement_;
                    candidate.value.generation = value.generation;
                    candidate.value.epoch = value.epoch;
                    candidate.value.source_seq = value.source_seq;
                    values_[i] = signal_store::evaluate_replacement(value, candidate, now_ns).effective;
                } else {
                    values_[i] = value;
                }
            }
            else
                values_[i].reset();
        }
        active_ = true;
    }

    void end() noexcept { active_ = false; }

    std::optional<signal_store::Value> read(std::uint16_t slot) const noexcept {
        return active_ ? captured(slot) : std::nullopt;
    }

    // Internal capture by the dispatch owner after the hook. The SDK read
    // remains inaccessible outside the active snapshot.
    std::optional<signal_store::Value> captured(std::uint16_t slot) const noexcept {
        const auto position = std::lower_bound(slots_.begin(), slots_.end(), slot);
        if (position == slots_.end() || *position != slot) return std::nullopt;
        return values_[position - slots_.begin()];
    }

private:
    const signal_store::Store& store_;
    std::uint32_t generation_;
    std::vector<std::uint16_t> slots_;
    std::vector<std::optional<signal_store::Value>> values_;
    std::optional<signal_store::Replacement> replacement_;
    std::uint16_t selected_slot_ = 0;
    bool active_ = false;
};

} // namespace vclp::scheduler
