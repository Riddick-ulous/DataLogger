#pragma once

// Linux Virtual ECU recorder route. One atomic FIFO record per admitted
// commit, with a bounded kernel queue and no waiting in the receiver.
#if defined(__linux__)
#include "core/runtime/host.hpp"
#include "services/capture/host_record_blocks.hpp"
#include <memory>
#include <bit>
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace vclp::capture {
class HostProfileB {
public:
    static constexpr unsigned max_channels = 1024;
    struct Binding { std::uint16_t slot; std::uint8_t type, context; };

    ~HostProfileB() { stop(); }

    bool start(const char* fifo, std::uint64_t interval, runtime::SourceIdentity source, runtime::SourceIdentity slow_source,
               std::uint32_t generation, std::span<const Binding> selection, unsigned fifo_bytes, bool coherent, unsigned block_count) {
        if (fd_ >= 0 || selection.empty() || selection.size() > bindings_.size()) return false;
        std::size_t row_bytes = coherent ? 60 : 16;
        for (auto item : selection) {
            if (!item.type || item.type > widths.size()) return false;
            row_bytes += widths[item.type - 1] + (coherent ? 2 : 50);
        }
        if ((!block_count && row_bytes > 4096) || block_count > 64 || row_bytes > 65536) return false;
        std::copy(selection.begin(), selection.end(), bindings_.begin());
        selected_ = selection.size();
        coherent_ = coherent;
        fd_ = ::open(fifo, O_NOFOLLOW | O_WRONLY | O_NONBLOCK | O_CLOEXEC);
        struct stat info{};
        if (fd_ < 0 || ::fstat(fd_, &info) || !S_ISFIFO(info.st_mode)) {
            stop();
            return false;
        }
        pipe_bytes = ::fcntl(fd_, F_SETPIPE_SZ, fifo_bytes);
        if (pipe_bytes < 512 || pipe_bytes > static_cast<int>(fifo_bytes)) {
            stop();
            return false;
        }
        source_ = source;
        slow_source_ = slow_source;
        snapshots_ = {};
        generation_ = generation;
        interval_ = interval;
        next_ = accepted = lost = 0;
        revisions_ = 0;
        invalidated_ = false;
        block_high_water = 0;
        block_bytes = 0;
        if (block_count) {
            try {
                blocks_ = std::make_unique<HostRecordBlocks>();
                blocks_->start(fd_, row_bytes, block_count);
                block_bytes = row_bytes * block_count;
            } catch (...) {
                stop();
                return false;
            }
        }
        return true;
    }

    bool revision(const runtime::ParameterRevision& digest) noexcept {
        if (fd_ < 0 || revisions_ == references_.size()) return false;
        for (std::size_t i = 0; i < revisions_; ++i)
            if (references_[i] == digest) return false;
        references_[revisions_++] = digest;
        return true;
    }

    void observe(std::span<const runtime::Output> values, const runtime::CommitIdentity& id) noexcept {
        if (fd_ < 0 || invalidated_) return;
        const unsigned context = id.source == source_ ? 1 : id.source == slow_source_ ? 2 : 0;
        if (!context || id.generation != generation_) {
            ++lost;
            invalidated_ = true;
            return;
        }
        std::uint32_t reference = 0;
        if (id.parameter_revision)
            for (std::uint32_t i = 0; i < revisions_; ++i)
                if (references_[i] == *id.parameter_revision) { reference = i + 1; break; }
        for (std::size_t i = 0; i < selected_; ++i) {
            const auto binding = bindings_[i];
            if (binding.context != context) continue;
            const auto sample = std::find_if(values.begin(), values.end(), [&](const auto& output) {
                return output.slot == binding.slot;
            });
            if (sample == values.end() || sample->value.type != binding.type || sample->value.epoch != 0 ||
                (id.parameter_revision && !reference)) {
                snapshots_[i] = {};
                ++lost;
                continue;
            }
            snapshots_[i] = {sample->value, id, reference, true};
        }
    }

    void sample(std::uint64_t time) noexcept {
        if (fd_ < 0 || invalidated_ || time < next_) return;
        for (std::size_t i = 0; i < selected_; ++i)
            if (!snapshots_[i].valid) return;
        const auto& first = snapshots_[0];
        if (coherent_) {
            if (first.id.dispatch_ns != time) return;
            for (std::size_t i = 1; i < selected_; ++i) {
                const auto& current = snapshots_[i];
                if (current.id.source != first.id.source || current.id.commit_sequence != first.id.commit_sequence ||
                    current.id.release_sequence != first.id.release_sequence ||
                    current.id.dispatch_ns != first.id.dispatch_ns ||
                    current.value.source_ns != first.value.source_ns ||
                    current.value.source_seq != first.value.source_seq || current.revision != first.revision) {
                    ++lost;
                    return;
                }
            }
        }
        next_ = time + std::min(interval_, UINT64_MAX - time);
        static_assert(std::endian::native == std::endian::little);
        std::array<std::byte, 60 + max_channels * 58> row;
        auto* cursor = row.data();
        const auto put = [&](auto field) {
            std::memcpy(cursor, &field, sizeof field);
            cursor += sizeof field;
        };
        put(static_cast<double>(time) / 1e9);
        put(time);
        if (coherent_) {
            put(first.id.dispatch_ns);
            put(first.value.source_ns);
            put(first.id.commit_sequence);
            put(first.id.release_sequence);
            put(first.value.source_seq);
            put(std::uint32_t{0});
            put(first.revision);
        }
        for (std::size_t i = 0; i < selected_; ++i) {
            const auto binding = bindings_[i];
            const auto& snapshot = snapshots_[i];
            const auto& value = snapshot.value;
            const auto& id = snapshot.id;
            const auto width = widths[binding.type - 1];
            std::memcpy(cursor, &value.bits, width);
            cursor += width;
            if (!coherent_) {
                put(std::uint32_t{binding.context});
                put(value.source_seq);
                put(value.source_ns);
                put(id.dispatch_ns);
                put(id.commit_sequence);
                put(id.release_sequence);
                put(snapshot.revision);
                put(std::uint32_t{0});
            }
            put(value.quality);
            put(std::uint8_t(id.dispatch_ns != time));
        }
        const auto size = cursor - row.data();
        const bool queued = blocks_ ? blocks_->submit(std::span(row).first(size))
                                    : ::write(fd_, row.data(), size) == size;
        if (queued) ++accepted;
        else ++lost;
    }

    void stop() noexcept {
        if (blocks_) {
            blocks_->drain();
            const auto undone = blocks_->abandoned();
            lost += undone;
            accepted -= undone;
            block_high_water = blocks_->high_water;
            blocks_.reset();
        }
        if (fd_ >= 0) ::close(fd_);
        fd_ = -1;
    }

    int pending_bytes() const noexcept {
        int bytes = 0;
        return fd_ >= 0 && !::ioctl(fd_, FIONREAD, &bytes) ? bytes : 0;
    }

    std::uint64_t accepted = 0, lost = 0;
    int pipe_bytes = 0;
    unsigned block_high_water = 0;
    std::size_t block_bytes = 0;
    unsigned pool_peak() const noexcept { return blocks_ ? blocks_->high_water : block_high_water; }

private:
    static constexpr std::array<unsigned, 12> widths{1,1,2,2,4,4,8,8,4,8,1,4};
    std::unique_ptr<HostRecordBlocks> blocks_;
    bool invalidated_ = false;
    int fd_ = -1;
    std::uint64_t interval_ = 0, next_ = 0;
    struct Snapshot {
        vclp_value_t value;
        runtime::CommitIdentity id;
        std::uint32_t revision;
        bool valid;
    };
    runtime::SourceIdentity source_{}, slow_source_{};
    std::array<Snapshot, max_channels> snapshots_{};
    std::uint32_t generation_ = 0;
    std::array<Binding, max_channels> bindings_{};
    std::size_t selected_ = 0;
    bool coherent_ = false;
    std::array<runtime::ParameterRevision, 32> references_{};
    std::size_t revisions_ = 0;
};
}
#endif
