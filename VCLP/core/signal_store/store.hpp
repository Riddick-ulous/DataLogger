#pragma once

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <optional>
#include <stdexcept>
#include <span>

namespace vclp::signal_store {

constexpr std::size_t kMaxSlots = 65536;

struct Value {
    std::uint64_t bits = 0;
    std::uint64_t source_ns = 0;
    std::uint64_t rx_ns = 0;
    std::uint32_t source_seq = 0;
    std::uint32_t epoch = 0;
    std::uint32_t generation = 0;
    std::uint8_t quality = 0;
    std::uint8_t type = 0;
};

constexpr std::uint8_t kQualityStale = 1U << 1;
constexpr std::uint8_t kQualityTimeUncertain = 1U << 3;
constexpr std::uint8_t kQualitySourceReset = 1U << 4;
constexpr std::uint8_t kQualityValid = 1U;
constexpr std::uint8_t kQualitySubstituted = 1U << 6;

struct TimeContext {
    bool source_known = false;
    bool rx_known = false;
    bool same_domain_epoch = false;
};

struct TimingView {
    Value original;
    std::uint8_t effective_quality = 0;
    std::optional<std::uint64_t> age_ns;
    std::optional<std::uint64_t> latency_ns;
};

// Host-only effective view. An explicit, typed replacement never mutates the
// producer's original publication. Policy, authorization and activation are
// outside this view and must be checked before supplying a replacement.
struct Replacement {
    Value value;
    std::uint64_t source_id = 0;
    std::uint64_t valid_until_ns = 0;
};

struct EffectiveView {
    Value original;
    Value effective;
    std::uint64_t replacement_source_id = 0;
    bool substituted = false;
};

inline EffectiveView evaluate_replacement(const Value& original,
                                          const std::optional<Replacement>& replacement,
                                          std::uint64_t now_ns) noexcept {
    EffectiveView result{.original = original, .effective = original};
    if (!replacement || replacement->source_id == 0 ||
        replacement->value.type != original.type ||
        !(replacement->value.quality & kQualityValid) ||
        now_ns > replacement->valid_until_ns) return result;
    result.effective = replacement->value;
    result.effective.quality |= kQualitySubstituted;
    result.replacement_source_id = replacement->source_id;
    result.substituted = true;
    return result;
}

// Derived metadata never alters the recorded original. Clock compatibility
// must be established by the time service; zero is a valid timestamp.
inline TimingView evaluate_timing(const Value& value, std::uint64_t now_ns,
                                  std::uint64_t max_age_ns, TimeContext context) noexcept {
    TimingView result{.original = value, .effective_quality = value.quality};
    if (!context.source_known || !context.same_domain_epoch || now_ns < value.source_ns) {
        result.effective_quality |= kQualityTimeUncertain;
        return result;
    }
    result.age_ns = now_ns - value.source_ns;
    if (*result.age_ns > max_age_ns) result.effective_quality |= kQualityStale;
    if (context.rx_known) {
        if (value.rx_ns >= value.source_ns) {
            result.latency_ns = value.rx_ns - value.source_ns;
        } else {
            result.effective_quality |= kQualityTimeUncertain;
        }
    }
    return result;
}

// Host reference. A slot has one configured owner; no heap or lock wait occurs
// in publish/read. Value fields are atomic to avoid C++ data races.
class Store {
public:
    explicit Store(std::size_t count) : count_(checked_count(count)), slots_(new Slot[count_]) {}

    bool configure(std::size_t index, std::uint32_t owner, std::uint8_t type) noexcept {
        if (index >= count_ || owner == 0 || type == 0) return false;
        auto& slot = slots_[index];
        if (slot.configured.exchange(true, std::memory_order_acq_rel)) return false;
        slot.owner.store(owner, std::memory_order_relaxed);
        slot.type.store(type, std::memory_order_release);
        return true;
    }

    bool publish(std::size_t index, std::uint32_t owner, const Value& value) noexcept {
        if (index >= count_) return false;
        auto& s = slots_[index];
        if (s.type.load(std::memory_order_acquire) != value.type ||
            s.owner.load(std::memory_order_relaxed) != owner) return false;
        if (s.writing.test_and_set(std::memory_order_acquire)) return false;
        const bool accepted = accepts(s, value);
        if (accepted) write(s, value);
        s.writing.clear(std::memory_order_release);
        return accepted;
    }

    struct Update {
        std::size_t index;
        std::uint32_t owner;
        Value value;
    };

    // Host dispatch unit. The owning consumer calls readers of the batch only
    // after return. Ordinary concurrent per-slot reads have scalar semantics.
    bool publish_batch(std::span<const Update> batch) noexcept {
        std::size_t locked = 0;
        for (const auto& item : batch) {
            if (item.index >= count_ || item.owner == 0 ||
                (locked && batch[locked - 1].index >= item.index)) break;
            auto& slot = slots_[item.index];
            if (slot.type.load(std::memory_order_acquire) != item.value.type ||
                slot.owner.load(std::memory_order_relaxed) != item.owner ||
                slot.writing.test_and_set(std::memory_order_acquire)) break;
            ++locked;
            if (!accepts(slot, item.value)) {
                slot.writing.clear(std::memory_order_release);
                --locked;
                break;
            }
        }
        const bool accepted = locked == batch.size();
        if (accepted)
            for (const auto& item : batch) write(slots_[item.index], item.value);
        for (const auto& item : batch.first(locked))
            slots_[item.index].writing.clear(std::memory_order_release);
        return accepted;
    }

    bool read(std::size_t index, Value& out, unsigned attempts = 64) const noexcept {
        if (index >= count_ || slots_[index].type.load(std::memory_order_acquire) == 0) return false;
        const auto& s = slots_[index];
        for (unsigned attempt = 0; attempt < attempts; ++attempt) {
            const auto before = s.version.load();
            if (before == 0 || (before & 1U)) continue;
            Value candidate;
            candidate.bits = s.bits.load();
            candidate.source_ns = s.source_ns.load();
            candidate.rx_ns = s.rx_ns.load();
            candidate.source_seq = s.source_seq.load();
            candidate.epoch = s.epoch.load();
            candidate.generation = s.generation.load();
            candidate.quality = s.quality.load();
            candidate.type = s.type.load();
            if (before == s.version.load()) {
                out = candidate;
                return true;
            }
        }
        return false;
    }

    std::size_t size() const noexcept { return count_; }
    std::size_t reserved_slot_bytes() const noexcept { return count_ * sizeof(Slot); }

private:
    static std::size_t checked_count(std::size_t count) {
        if (count > kMaxSlots) throw std::invalid_argument("signal slot capacity exceeded");
        return count;
    }
    struct Slot {
        std::atomic<bool> configured{false};
        std::atomic_flag writing = ATOMIC_FLAG_INIT;
        std::atomic<std::uint32_t> owner{0};
        std::atomic<std::uint8_t> type{0};
        std::atomic<std::uint64_t> version{0};
        std::atomic<std::uint64_t> bits{0}, source_ns{0}, rx_ns{0};
        std::atomic<std::uint32_t> source_seq{0}, epoch{0}, generation{0};
        std::atomic<std::uint8_t> quality{0};
    };
    static bool accepts(const Slot& slot, const Value& value) noexcept {
        if (slot.version.load() == 0 || slot.epoch.load() != value.epoch ||
            slot.generation.load() != value.generation || (value.quality & kQualitySourceReset))
            return true;
        const auto delta = static_cast<std::uint32_t>(value.source_seq - slot.source_seq.load());
        return delta != 0 && delta < (1U << 31);
    }

    static void write(Slot& slot, const Value& value) noexcept {
        slot.version.fetch_add(1);
        slot.bits.store(value.bits);
        slot.source_ns.store(value.source_ns);
        slot.rx_ns.store(value.rx_ns);
        slot.source_seq.store(value.source_seq);
        slot.epoch.store(value.epoch);
        slot.generation.store(value.generation);
        slot.quality.store(value.quality);
        slot.version.fetch_add(1);
    }
    std::size_t count_;
    std::unique_ptr<Slot[]> slots_;
};

} // namespace vclp::signal_store
