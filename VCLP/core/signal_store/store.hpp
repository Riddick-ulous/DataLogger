#pragma once

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <stdexcept>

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
        s.version.fetch_add(1);
        s.bits.store(value.bits);
        s.source_ns.store(value.source_ns);
        s.rx_ns.store(value.rx_ns);
        s.source_seq.store(value.source_seq);
        s.epoch.store(value.epoch);
        s.generation.store(value.generation);
        s.quality.store(value.quality);
        s.version.fetch_add(1);
        s.writing.clear(std::memory_order_release);
        return true;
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
    std::size_t count_;
    std::unique_ptr<Slot[]> slots_;
};

} // namespace vclp::signal_store
