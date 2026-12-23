#pragma once

// VCPB v1 is a Host-private Linux FIFO block, not an ICD wire format.
// All integers are little-endian. Each fixed 2160-byte block represents one
// accepted StoreReceiver commit: a 112-byte header followed by at most 64
// 32-byte observations; unused observation space is zero-filled.
//
// Header offsets: magic[4]="VCPB"; version:u16@4; header_bytes:u16@6;
// block_bytes:u32@8; count:u16@12; flags:u16@14 (bit 0 = revision present,
// bit 1 = producer-loss counter present; absent when the native owner does not provide one);
// boot[16]@16; node:u8@32; core:u8@33; time_domain:u16@34; task:u32@36;
// publication_generation:u32@40; release:u64@44; commit:u64@52;
// dispatch_ns:u64@60; revision_present:u8@68; reserved[3]@69;
// parameter_revision[32]@72; producer_lost_before:u32@104 (zero/unknown when flag 1 is clear);
// transport_lost_before:u32@108.
//
// Observation offsets within each 32-byte entry: slot:u16@0; scalar_type:u8@2;
// quality:u8@3; exact_value_bits:u64@4; source_ns:u64@12; source_seq:u32@20;
// source_epoch:u32@24; value_generation:u32@28. No native object bytes,
// pointers, optional values, or text cross this boundary.
#if defined(__linux__)
#include "core/runtime/host.hpp"
#include "services/capture/host_record_blocks.hpp"

#include <array>
#include <algorithm>
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <fcntl.h>
#include <memory>
#include <span>
#include <string>
#include <string_view>
#include <sys/stat.h>
#include <unistd.h>

namespace vclp::capture {

class HostPublication {
public:
    static constexpr std::size_t header_bytes = 112;
    static constexpr std::size_t observation_bytes = 32;
    static constexpr unsigned max_observations_per_commit = 64;
    static constexpr unsigned max_selected_slots = 256;
    static constexpr std::size_t block_bytes =
        header_bytes + observation_bytes * max_observations_per_commit;

    struct Selection { std::uint16_t slot; std::uint8_t type; };
    struct Status {
        bool active;
        bool failed;
        std::uint64_t accepted;
        std::uint64_t lost;
        unsigned occupancy;
        unsigned depth;
        unsigned high_water;
        std::size_t capacity_bytes;
    };

    ~HostPublication() { stop(); }

    bool start(std::string_view path, std::span<const Selection> selected, unsigned depth) noexcept {
        if (active_ || !valid_selection(selected) || depth == 0 || depth > 64 || path.empty())
            return false;
        const std::string owned_path(path);
        const int fd = ::open(owned_path.c_str(), O_WRONLY | O_NONBLOCK | O_NOFOLLOW | O_CLOEXEC);
        if (fd < 0) return false;
        struct stat info{};
        if (::fstat(fd, &info) || !S_ISFIFO(info.st_mode)) {
            ::close(fd);
            return false;
        }
        std::copy(selected.begin(), selected.end(), selected_.begin());
        selected_count_ = selected.size();
        try {
            blocks_ = std::make_unique<HostRecordBlocks>();
            blocks_->start(fd, block_bytes, depth);
        } catch (...) {
            blocks_.reset();
            ::close(fd);
            return false;
        }
        fd_ = fd;
        depth_ = depth;
        capacity_bytes_ = block_bytes * depth;
        transport_failed_ = false;
        active_ = true;
        return true;
    }

    bool replace_selection(std::span<const Selection> selected) noexcept {
        if (!active_ || !valid_selection(selected)) return false;
        std::copy(selected.begin(), selected.end(), selected_.begin());
        selected_count_ = selected.size();
        return true;
    }

    bool publish(std::span<const runtime::Output> values,
                 const runtime::CommitIdentity& identity) noexcept {
        if (!active_ || !blocks_) return false;
        const auto count = selected_values(values);
        if (count == 0) return true;
        if (count > max_observations_per_commit || blocks_->failed()) {
            ++lost_;
            return false;
        }
        block_.fill(std::byte{});
        block_[0] = std::byte{'V'}; block_[1] = std::byte{'C'};
        block_[2] = std::byte{'P'}; block_[3] = std::byte{'B'};
        store_le<std::uint16_t>(4, 1);
        store_le<std::uint16_t>(6, header_bytes);
        store_le<std::uint32_t>(8, block_bytes);
        store_le<std::uint16_t>(12, static_cast<std::uint16_t>(count));
        // The current runtime commit contract has no producer-loss counter.
        // Keep the field explicit and mark it unavailable instead of borrowing
        // the independent Recording Capture loss counter.
        store_le<std::uint16_t>(14, identity.parameter_revision ? 1 : 0);
        std::copy(identity.source.boot.begin(), identity.source.boot.end(),
                  reinterpret_cast<std::uint8_t*>(block_.data() + 16));
        store_le<std::uint8_t>(32, identity.source.node);
        store_le<std::uint8_t>(33, identity.source.core);
        store_le<std::uint16_t>(34, identity.source.time_domain);
        store_le<std::uint32_t>(36, identity.source.task);
        store_le<std::uint32_t>(40, identity.generation);
        store_le<std::uint64_t>(44, identity.release_sequence);
        store_le<std::uint64_t>(52, identity.commit_sequence);
        store_le<std::uint64_t>(60, identity.dispatch_ns);
        store_le<std::uint8_t>(68, identity.parameter_revision ? 1 : 0);
        if (identity.parameter_revision)
            std::copy(identity.parameter_revision->begin(), identity.parameter_revision->end(),
                      reinterpret_cast<std::uint8_t*>(block_.data() + 72));
        store_le<std::uint32_t>(104, 0);
        store_le<std::uint32_t>(108, static_cast<std::uint32_t>(std::min<std::uint64_t>(lost_, UINT32_MAX)));

        std::size_t out = header_bytes;
        for (const auto& value : values) {
            const auto* binding = find(value.slot);
            if (!binding) continue;
            if (value.value.type != binding->type || value.value.generation != identity.generation ||
                value.value.reserved || (value.value.quality & 0x80U)) {
                ++lost_;
                return false;
            }
            store_le<std::uint16_t>(out, value.slot);
            store_le<std::uint8_t>(out + 2, value.value.type);
            store_le<std::uint8_t>(out + 3, value.value.quality);
            store_le<std::uint64_t>(out + 4, value.value.bits);
            store_le<std::uint64_t>(out + 12, value.value.source_ns);
            store_le<std::uint32_t>(out + 20, value.value.source_seq);
            store_le<std::uint32_t>(out + 24, value.value.epoch);
            store_le<std::uint32_t>(out + 28, value.value.generation);
            out += observation_bytes;
        }
        if (out != header_bytes + count * observation_bytes ||
            !blocks_->submit(block_)) {
            ++lost_;
            return false;
        }
        ++accepted_;
        return true;
    }

    Status status() const noexcept {
        return {active_, transport_failed_ || (blocks_ && blocks_->failed()), accepted_, lost_,
                blocks_ ? blocks_->occupancy() : 0, depth_,
                blocks_ ? blocks_->high_water : high_water_,
                blocks_ ? blocks_->capacity_bytes() : capacity_bytes_};
    }

    void detach() noexcept {
        active_ = false;
        selected_count_ = 0;
        if (blocks_) blocks_->request_drain();
    }

    bool finish_if_ready() noexcept {
        if (blocks_ && !blocks_->finish_if_ready()) return false;
        if (blocks_) {
            transport_failed_ = blocks_->failed();
            lost_ += blocks_->abandoned();
            high_water_ = std::max(high_water_, blocks_->high_water);
            blocks_.reset();
        }
        if (fd_ >= 0) ::close(fd_);
        fd_ = -1;
        return true;
    }

    void stop() noexcept {
        detach();
        if (blocks_) blocks_->drain();
        (void)finish_if_ready();
    }

private:
    template<class Integer>
    void store_le(std::size_t offset, Integer value) noexcept {
        for (std::size_t index = 0; index < sizeof(Integer); ++index)
            block_[offset + index] = static_cast<std::byte>((value >> (index * 8)) & 0xffU);
    }

    static bool valid_selection(std::span<const Selection> selected) noexcept {
        if (selected.empty() || selected.size() > max_selected_slots) return false;
        for (std::size_t index = 0; index < selected.size(); ++index) {
            if (selected[index].type == 0 || selected[index].type > 12 ||
                (index && selected[index - 1].slot >= selected[index].slot)) return false;
        }
        return true;
    }

    const Selection* find(std::uint16_t slot) const noexcept {
        const auto end = selected_.begin() + static_cast<std::ptrdiff_t>(selected_count_);
        const auto it = std::lower_bound(selected_.begin(), end, slot,
                                         [](const Selection& item, std::uint16_t value) {
                                             return item.slot < value;
                                         });
        return it != end && it->slot == slot ? &*it : nullptr;
    }

    std::size_t selected_values(std::span<const runtime::Output> values) const noexcept {
        std::size_t count = 0;
        for (const auto& value : values) if (find(value.slot)) ++count;
        return count;
    }

    std::array<Selection, max_selected_slots> selected_{};
    std::size_t selected_count_ = 0;
    std::array<std::byte, block_bytes> block_{};
    std::unique_ptr<HostRecordBlocks> blocks_;
    int fd_ = -1;
    bool active_ = false;
    bool transport_failed_ = false;
    std::uint64_t accepted_ = 0, lost_ = 0;
    unsigned high_water_ = 0, depth_ = 0;
    std::size_t capacity_bytes_ = 0;
};
}
#endif
