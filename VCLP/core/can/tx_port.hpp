#pragma once

#include "contracts/abi/vclp_abi.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <span>
#include <stdexcept>
#include <vector>

namespace vclp::can {

inline constexpr unsigned tx_size = 96;
inline constexpr std::array<unsigned, 16> dlc_lengths{0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};

struct TxRoute {
    std::uint32_t id;
    std::uint8_t bus;
    std::uint8_t format; // exact IDE, FDF, BRS and RTR request bits
    bool operator==(const TxRoute&) const = default;
};

struct TxRequest {
    std::array<std::uint8_t, tx_size> bytes;
    std::uint64_t accepted_ns;
    std::uint32_t generation;

    std::uint64_t le(unsigned offset, unsigned width) const noexcept {
        std::uint64_t value = 0;
        for (unsigned i = 0; i < width; ++i)
            value |= std::uint64_t(bytes[offset + i]) << (8 * i);
        return value;
    }
};

struct TxDiagnostics {
    std::atomic<std::uint32_t> accepted{}, invalid{}, denied{}, expired{}, full{}, off{}, stale{}, peak{};
};

// One admitted producer and one drain owner. Controller state/generation
// configuration is serialized by the host at a quiescent dispatch boundary.
// This copies the existing ICD-05 bytes, with no pointer in the queue.
class TxPort {
public:
    TxPort(std::uint32_t generation, unsigned depth, std::span<const TxRoute> routes)
        : generation_(generation), ring_(checked_depth(depth)), mask_(depth - 1) {
        if (routes.empty() || routes.size() > 32)
            throw std::invalid_argument("invalid TX route count");
        routes_.assign(routes.begin(), routes.end());
        for (std::size_t i = 0; i < routes_.size(); ++i) {
            const auto& route = routes_[i];
            if (route.bus >= 8 || route.id > ((route.format & 1) ? 0x1fffffffU : 0x7ffU) ||
                !valid_format(route.format) ||
                std::find(routes_.begin(), routes_.begin() + i, route) != routes_.begin() + i)
                throw std::invalid_argument("invalid TX route");
        }
    }

    // Bind once at admission so two producer contexts cannot share an SPSC port.
    bool claim(std::uint32_t generation) noexcept {
        if (claimed_ || retired_ || generation != generation_) return false;
        claimed_ = true;
        return true;
    }

    void controller(unsigned bus, bool off) noexcept {
        if (bus < off_.size()) off_[bus] = off;
    }

    // Retire this deployment. A new owner must install a new port.
    void retire() noexcept { retired_ = true; }

    vclp_status_t submit(std::uint32_t generation, std::uint64_t now,
                         const void* data, std::uint32_t size) noexcept {
        if (retired_ || generation != generation_)
            return reject(diagnostics.stale, VCLP_STALE);
        if (!data || size != tx_size)
            return reject(diagnostics.invalid, VCLP_INVALID);
        TxRequest request{{}, now, generation};
        std::copy_n(static_cast<const std::uint8_t*>(data), tx_size, request.bytes.begin());
        const auto& b = request.bytes;
        const auto bus = b[24], dlc = b[25], flags = b[26], length = b[27];
        const auto id = request.le(20, 4);
        const auto earliest = request.le(0, 8), deadline = request.le(8, 8);
        if (bus >= 8 || !valid_format(flags) || dlc > ((flags & 2) ? 15 : 8) ||
            id > ((flags & 1) ? 0x1fffffffU : 0x7ffU) ||
            length != ((flags & 16) ? 0 : dlc_lengths[dlc]) || earliest > deadline ||
            b[29] || b[30] || b[31] ||
            std::any_of(b.begin() + 32 + length, b.end(), [](auto byte) { return byte != 0; }))
            return reject(diagnostics.invalid, VCLP_INVALID);
        if (std::find(routes_.begin(), routes_.end(), TxRoute{static_cast<std::uint32_t>(id), bus, flags}) ==
            routes_.end())
            return reject(diagnostics.denied, VCLP_DENIED);
        if (deadline <= now) return reject(diagnostics.expired, VCLP_TIMEOUT);
        if (off_[bus]) return reject(diagnostics.off, VCLP_BUSY);
        const auto head = head_.load(std::memory_order_relaxed);
        const auto used = head - tail_.load(std::memory_order_acquire);
        if (used == ring_.size()) return reject(diagnostics.full, VCLP_NO_RESOURCE);
        ring_[head & mask_] = request;
        head_.store(head + 1, std::memory_order_release);
        ++diagnostics.accepted;
        if (used + 1 > diagnostics.peak.load(std::memory_order_relaxed))
            diagnostics.peak.store(used + 1, std::memory_order_relaxed);
        return VCLP_OK;
    }

    template<class Receive>
    bool drain(std::uint32_t generation, Receive&& receive) {
        const auto tail = tail_.load(std::memory_order_relaxed);
        if (tail == head_.load(std::memory_order_acquire)) return false;
        const auto request = ring_[tail & mask_];
        tail_.store(tail + 1, std::memory_order_release);
        if (retired_ || request.generation != generation)
            ++diagnostics.stale;
        else
            receive(request);
        return true;
    }

    TxDiagnostics diagnostics;

private:
    static unsigned checked_depth(unsigned depth) {
        if (!std::has_single_bit(depth) || depth > 256)
            throw std::invalid_argument("invalid TX queue depth");
        return depth;
    }

    static bool valid_format(unsigned flags) noexcept {
        return !(flags & ~23U) && ((flags & 2) ? !(flags & 16) : !(flags & 4));
    }

    static vclp_status_t reject(std::atomic<std::uint32_t>& counter, vclp_status_t code) noexcept {
        counter.fetch_add(1, std::memory_order_relaxed);
        return code;
    }

    const std::uint32_t generation_;
    std::vector<TxRoute> routes_;
    std::vector<TxRequest> ring_;
    const unsigned mask_;
    std::array<bool, 8> off_{};
    bool claimed_ = false, retired_ = false;
    alignas(64) std::atomic<std::uint32_t> head_{};
    alignas(64) std::atomic<std::uint32_t> tail_{};
};

} // namespace vclp::can
