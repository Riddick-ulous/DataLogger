#pragma once

#include "core/compat/scalar_bit_cast.hpp"

#include "core/signal_store/store.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <utility>
#include <vector>

namespace vclp::can {

struct Frame {
    std::uint32_t id, sequence, epoch;
    std::uint64_t source_ns, rx_ns;
    std::uint8_t bus, length, quality;
    bool extended;
    std::array<std::uint8_t, 64> payload;
};

struct Field {
    unsigned start, width;
    bool motorola, signed_value;
};

inline std::optional<std::uint64_t> extract(const Frame& frame, Field field) noexcept {
    if (!field.width || field.width > 64 || field.start >= 512 || frame.length > 64)
        return std::nullopt;
    std::uint64_t bits = 0;
    unsigned bit = field.start;
    for (unsigned index = 0; index < field.width; ++index) {
        if (bit >= frame.length * 8U) return std::nullopt;
        const auto value = std::uint64_t{(frame.payload[bit / 8] >> (bit % 8)) & 1U};
        if (field.motorola) {
            bits = (bits << 1) | value;
            bit = bit % 8 ? bit - 1 : bit + 15;
        } else {
            bits |= value << index;
            ++bit;
        }
    }
    return bits;
}

struct Signal {
    std::uint16_t slot;
    Field field;
    double factor, offset;
    std::optional<std::uint64_t> mux;
};

enum class Result { decoded, unmatched, malformed, store_rejected };

// One generated route per instance. The caller retains independent Raw CAN
// and dispatches frames by bus, IDE and ID. Signal output is typed f64.
class RxRoute {
public:
    RxRoute(signal_store::Store& store, std::uint32_t owner, std::uint32_t generation,
            std::uint8_t bus, std::uint32_t id, bool extended,
            std::optional<Field> mux, std::vector<Signal> signals)
        : store_(store), owner_(owner), generation_(generation), id_(id), bus_(bus),
          extended_(extended), mux_(mux), signals_(std::move(signals)),
          updates_(signals_.size()) {
        if (!owner || bus > 7 || id > (extended ? 0x1fffffffU : 0x7ffU) ||
            signals_.empty() || signals_.size() > store.size())
            throw std::invalid_argument("invalid CAN route");
        std::sort(signals_.begin(), signals_.end(), [](const auto& a, const auto& b) {
            return a.slot < b.slot;
        });
        for (std::size_t i = 0; i < signals_.size(); ++i) {
            const auto& signal = signals_[i];
            if (signal.slot >= store.size() || (i && signals_[i-1].slot == signal.slot) ||
                !std::isfinite(signal.factor) || !std::isfinite(signal.offset) ||
                (signal.mux && !mux))
                throw std::invalid_argument("invalid CAN signal binding");
        }
    }

    Result decode(const Frame& frame) noexcept {
        if (frame.id != id_ || frame.bus != bus_ || frame.extended != extended_)
            return Result::unmatched;
        const auto mux_value = mux_ ? extract(frame, *mux_) : std::nullopt;
        if ((mux_ && !mux_value) || (frame.quality & 0x80)) return Result::malformed;
        std::size_t used = 0;
        for (const auto& signal : signals_) {
            if (signal.mux && signal.mux != mux_value) continue;
            const auto raw = extract(frame, signal.field);
            if (!raw) return Result::malformed;
            double number = static_cast<double>(*raw);
            if (signal.field.signed_value) {
                const auto top = std::uint64_t{1} << (signal.field.width - 1);
                const auto signed_bits = (*raw ^ top) - top;
                number = static_cast<double>(vclp::compat::scalar_bit_cast<std::int64_t>(signed_bits));
            }
            const auto scaled = number * signal.factor + signal.offset;
            if (!std::isfinite(scaled)) return Result::malformed;
            updates_[used++] = {signal.slot, owner_,
                {vclp::compat::scalar_bit_cast<std::uint64_t>(scaled), frame.source_ns, frame.rx_ns,
                 frame.sequence, frame.epoch, generation_, frame.quality, 10}};
        }
        if (!used) return Result::unmatched;
        return store_.publish_batch(std::span{updates_}.first(used))
            ? Result::decoded : Result::store_rejected;
    }

private:
    signal_store::Store& store_;
    std::uint32_t owner_, generation_, id_;
    std::uint8_t bus_;
    bool extended_;
    std::optional<Field> mux_;
    std::vector<Signal> signals_;
    std::vector<signal_store::Store::Update> updates_;
};

} // namespace vclp::can
