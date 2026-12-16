#pragma once

#include "core/signal_store/store.hpp"

#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <utility>
#include <vector>

namespace vclp::scheduler {

struct InputFreshness {
    std::uint64_t max_age_ns;
    bool invalidate_stale;
};

// Host-local task input view. Each slot is coherent and fenced by its admitted
// producer generation, which defaults to the task's deployment generation.
class TaskSnapshot {
public:
    TaskSnapshot(const signal_store::Store& store, std::uint32_t generation,
                 std::vector<std::uint16_t> slots)
        : store_(store), slots_(std::move(slots)), generations_(slots_.size(), generation),
          values_(slots_.size()), freshness_(slots_.size()) {
        std::sort(slots_.begin(), slots_.end());
        if ((!slots_.empty() && slots_.back() >= store_.size()) ||
            std::adjacent_find(slots_.begin(), slots_.end()) != slots_.end())
            throw std::invalid_argument("invalid snapshot subscription");
    }

    // The control owner rebinds a subscribed source at a quiescent boundary.
    bool bind_generation(std::uint16_t slot, std::uint32_t generation) noexcept {
        if (active_) return false;
        const auto position = std::lower_bound(slots_.begin(), slots_.end(), slot);
        if (position == slots_.end() || *position != slot) return false;
        const auto index = position - slots_.begin();
        generations_[index] = generation;
        values_[index].reset();
        return true;
    }

    bool select(std::uint16_t slot, const std::optional<signal_store::Replacement>& replacement) noexcept {
        if (active_ || !std::binary_search(slots_.begin(), slots_.end(), slot)) return false;
        selected_slot_ = slot;
        replacement_ = replacement;
        return true;
    }

    bool set_freshness(std::uint16_t slot, InputFreshness policy) noexcept {
        if (active_) return false;
        const auto position = std::lower_bound(slots_.begin(), slots_.end(), slot);
        if (position == slots_.end() || *position != slot) return false;
        freshness_[position - slots_.begin()] = policy;
        return true;
    }

    void begin(std::uint64_t now_ns = 0) noexcept {
        for (std::size_t i = 0; i < slots_.size(); ++i) {
            signal_store::Value value;
            if (store_.read(slots_[i], value) && value.generation == generations_[i]) {
                if (replacement_ && slots_[i] == selected_slot_) {
                    auto candidate = *replacement_;
                    candidate.value.generation = value.generation;
                    candidate.value.epoch = value.epoch;
                    candidate.value.source_seq = value.source_seq;
                    values_[i] = signal_store::evaluate_replacement(value, candidate, now_ns).effective;
                } else {
                    values_[i] = value;
                }
                auto& effective = *values_[i];
                const auto& policy = freshness_[i];
                if (policy && now_ns >= effective.source_ns &&
                    now_ns - effective.source_ns > policy->max_age_ns) {
                    effective.quality |= signal_store::kQualityStale;
                    if (policy->invalidate_stale)
                        effective.quality &= ~signal_store::kQualityValid;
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
    std::vector<std::uint16_t> slots_;
    std::vector<std::uint32_t> generations_;
    std::vector<std::optional<signal_store::Value>> values_;
    std::optional<signal_store::Replacement> replacement_;
    std::vector<std::optional<InputFreshness>> freshness_;
    std::uint16_t selected_slot_ = 0;
    bool active_ = false;
};

} // namespace vclp::scheduler
