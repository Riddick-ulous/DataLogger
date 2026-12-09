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

    void begin() noexcept {
        for (std::size_t i = 0; i < slots_.size(); ++i) {
            signal_store::Value value;
            if (store_.read(slots_[i], value) && value.generation == generation_)
                values_[i] = value;
            else
                values_[i].reset();
        }
        active_ = true;
    }

    void end() noexcept { active_ = false; }

    std::optional<signal_store::Value> read(std::uint16_t slot) const noexcept {
        if (!active_) return std::nullopt;
        const auto position = std::lower_bound(slots_.begin(), slots_.end(), slot);
        if (position == slots_.end() || *position != slot) return std::nullopt;
        return values_[position - slots_.begin()];
    }

private:
    const signal_store::Store& store_;
    std::uint32_t generation_;
    std::vector<std::uint16_t> slots_;
    std::vector<std::optional<signal_store::Value>> values_;
    bool active_ = false;
};

} // namespace vclp::scheduler
