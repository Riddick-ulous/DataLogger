#pragma once

// Linux Virtual ECU recorder route. One atomic FIFO record per admitted
// commit, with a bounded kernel queue and no waiting in the receiver.
#if defined(__linux__)
#include "core/runtime/host.hpp"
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
    struct Binding { std::uint16_t slot; std::uint8_t type; };

    ~HostProfileB() { stop(); }

    bool start(const char* fifo, std::uint64_t interval, runtime::SourceIdentity source,
               std::uint32_t generation, std::span<const Binding> selection) {
        if (fd_ >= 0 || selection.empty() || selection.size() > bindings_.size()) return false;
        for (auto item : selection)
            if (!item.type || item.type > 12) return false;
        std::copy(selection.begin(), selection.end(), bindings_.begin());
        selected_ = selection.size();
        fd_ = ::open(fifo, O_NOFOLLOW | O_WRONLY | O_NONBLOCK | O_CLOEXEC);
        struct stat info{};
        if (fd_ < 0 || ::fstat(fd_, &info) || !S_ISFIFO(info.st_mode)) {
            stop();
            return false;
        }
        pipe_bytes = ::fcntl(fd_, F_SETPIPE_SZ, 4096);
        if (pipe_bytes < 512 || pipe_bytes > 4096) {
            stop();
            return false;
        }
        source_ = source;
        generation_ = generation;
        interval_ = interval;
        next_ = accepted = lost = 0;
        revisions_ = 0;
        return true;
    }

    bool revision(const runtime::ParameterRevision& digest) noexcept {
        if (fd_ < 0 || revisions_ == references_.size()) return false;
        for (std::size_t i = 0; i < revisions_; ++i)
            if (references_[i] == digest) return false;
        references_[revisions_++] = digest;
        return true;
    }

    void publish(std::span<const runtime::Output> values, const runtime::CommitIdentity& id) noexcept {
        if (fd_ < 0) return;
        if (id.source != source_ || id.generation != generation_) {
            ++lost;
            stop();
            return;
        }
        if (id.dispatch_ns < next_) return;
        next_ = id.dispatch_ns + std::min(interval_, UINT64_MAX - id.dispatch_ns);
        std::uint32_t reference = 0;
        if (id.parameter_revision)
            for (std::uint32_t i = 0; i < revisions_; ++i)
                if (references_[i] == *id.parameter_revision) { reference = i + 1; break; }
        if (!reference) {
            ++lost;
            return;
        }
        static_assert(std::endian::native == std::endian::little);
        constexpr std::array<unsigned, 12> widths{1,1,2,2,4,4,8,8,4,8,1,4};
        std::array<std::byte, 16 + 12 * 58> row;
        auto* cursor = row.data();
        const auto put = [&](auto field) {
            std::memcpy(cursor, &field, sizeof field);
            cursor += sizeof field;
        };
        put(static_cast<double>(id.dispatch_ns) / 1e9);
        put(id.dispatch_ns);
        for (std::size_t i = 0; i < selected_; ++i) {
            const auto binding = bindings_[i];
            const auto sample = std::find_if(values.begin(), values.end(), [&](const auto& output) {
                return output.slot == binding.slot;
            });
            if (sample == values.end() || sample->value.type != binding.type || sample->value.epoch != 0) {
                ++lost;
                return;
            }
            const auto& value = sample->value;
            const auto width = widths[binding.type - 1];
            std::memcpy(cursor, &value.bits, width);
            cursor += width;
            put(std::uint32_t{1});
            put(value.source_seq);
            put(value.source_ns);
            put(id.dispatch_ns);
            put(id.commit_sequence);
            put(id.release_sequence);
            put(reference);
            put(std::uint32_t{0}); // recording loss is terminal status, not source loss
            put(value.quality);
            put(std::uint8_t{0});
        }
        const auto size = cursor - row.data();
        if (::write(fd_, row.data(), size) == size) ++accepted;
        else ++lost;
    }

    void stop() noexcept {
        if (fd_ >= 0) ::close(fd_);
        fd_ = -1;
    }

    int pending_bytes() const noexcept {
        int bytes = 0;
        return fd_ >= 0 && !::ioctl(fd_, FIONREAD, &bytes) ? bytes : 0;
    }

    std::uint64_t accepted = 0, lost = 0;
    int pipe_bytes = 0;

private:
    int fd_ = -1;
    std::uint64_t interval_ = 0, next_ = 0;
    runtime::SourceIdentity source_{};
    std::uint32_t generation_ = 0;
    std::array<Binding, 12> bindings_{};
    std::size_t selected_ = 0;
    std::array<runtime::ParameterRevision, 32> references_{};
    std::size_t revisions_ = 0;
};
}
#endif
