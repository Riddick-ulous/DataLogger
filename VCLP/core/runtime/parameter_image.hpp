#pragma once

#include "core/compat/scalar_bit_cast.hpp"

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <span>

namespace vclp::runtime {

struct ParameterHeader {
    std::uint16_t version;
    std::uint8_t kind, flags;
    std::uint32_t nx, ny, x, y, values, size, reserved;
};
static_assert(sizeof(ParameterHeader) == 32 && offsetof(ParameterHeader, size) == 24);

class ParameterImage {
public:
    explicit ParameterImage(std::span<const std::uint64_t> words) noexcept : words_(words) {
        if (words.size_bytes() >= sizeof(header))
            std::memcpy(&header, words.data(), sizeof(header));
    }

    static bool numeric(double value) noexcept { return std::abs(value) <= 0x1p200; }

    bool valid(unsigned kind, unsigned max_x, unsigned max_y) const noexcept {
        if (std::endian::native != std::endian::little || header.version != 1 ||
            header.kind != kind || (kind != 1 && kind != 2) || header.reserved ||
            !header.nx || header.nx > max_x || header.ny > max_y ||
            (kind == 1 ? header.ny != 0 : header.ny == 0) ||
            (header.flags & ~(kind == 1 ? 1U : 3U)) ||
            ((header.flags & 1) && header.nx == 1) ||
            ((header.flags & 2) && header.ny == 1))
            return false;
        const auto nx = std::uint64_t(header.nx), ny = std::uint64_t(header.ny);
        const auto offset = 32 + 8 * (nx + ny);
        const auto count = nx * (ny ? ny : 1);
        if (offset > UINT32_MAX || count > (UINT32_MAX - offset) / 8 ||
            header.x != 32 || header.y != (ny ? 32 + 8 * nx : 0) ||
            header.values != offset || header.size != offset + 8 * count ||
            header.size != words_.size_bytes()) return false;
        return valid_axis(header.x, header.nx) && valid_axis(header.y, header.ny) &&
            std::all_of(words_.begin() + header.values / 8, words_.end(), [](auto bits) {
                return numeric(vclp::compat::scalar_bit_cast<double>(bits));
            });
    }

    double element(unsigned offset, std::size_t index) const noexcept {
        return vclp::compat::scalar_bit_cast<double>(words_[offset / 8 + index]);
    }

    struct Interval { unsigned low, high; double weight; };
    Interval interval(unsigned offset, unsigned n, double query, bool extrapolate) const noexcept {
        if (n == 1) return {0, 0, 0};
        unsigned lo = 0, hi = n;
        while (lo < hi) {
            const unsigned mid = lo + (hi - lo) / 2;
            if (query < element(offset, mid)) hi = mid;
            else lo = mid + 1;
        }
        lo = std::clamp(lo, 1U, n - 1) - 1;
        const double a = element(offset, lo), b = element(offset, lo + 1);
        const double weight = (query - a) / (b - a);
        return {lo, lo + 1, extrapolate ? weight : std::clamp(weight, 0., 1.)};
    }

    static double lerp(double a, double b, double weight) noexcept {
        if (weight == 0) return a;
        if (weight == 1) return b;
        // Force binary64 intermediate rounding and prevent contraction.
        volatile double product = (b - a) * weight;
        return a + product;
    }

    ParameterHeader header{};
private:
    bool valid_axis(unsigned offset, unsigned n) const noexcept {
        for (unsigned i = 0; i < n; ++i) {
            const auto v = element(offset, i);
            if (!numeric(v) || (i && v - element(offset, i - 1) < 0x1p-200)) return false;
        }
        return true;
    }
    std::span<const std::uint64_t> words_;
};
}
