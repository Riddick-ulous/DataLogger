#pragma once

// Linux host diagnostic endpoint. One nonblocking atomic write per lookup.
#if defined(__linux__)
#include "core/runtime/host.hpp"
#include <bit>
#include <cstring>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace vclp::capture {
class HostLookupCapture {
public:
    ~HostLookupCapture() { stop(); }

    bool start(const char* fifo) {
        if (fd_ >= 0) return false;
        fd_ = ::open(fifo, O_NOFOLLOW | O_WRONLY | O_NONBLOCK | O_CLOEXEC);
        struct stat info{};
        if (fd_ < 0 || ::fstat(fd_, &info) || !S_ISFIFO(info.st_mode) ||
            ::fcntl(fd_, F_SETPIPE_SZ, 4096) != 4096) {
            stop();
            return false;
        }
        accepted = lost = 0;
        return true;
    }

    void publish(std::span<const runtime::LookupObservation> observations,
                 const runtime::CommitIdentity& id, vclp_status_t outcome, bool active_cell) noexcept {
        if (fd_ < 0) return;
        static_assert(std::endian::native == std::endian::little);
        for (const auto& entry : observations) {
            std::array<std::byte, 160> row;
            auto* cursor = row.data();
            const auto put = [&](const auto& field) {
                std::memcpy(cursor, &field, sizeof field);
                cursor += sizeof field;
            };
            put(static_cast<double>(id.dispatch_ns) / 1e9);
            put(id.dispatch_ns);
            put(id.release_sequence);
            put(id.commit_sequence);
            put(static_cast<std::int32_t>(outcome));
            put(entry.token);
            put(static_cast<std::uint32_t>(entry.ordinal));
            const auto& trace = entry.trace;
            put(trace.revision);
            put(trace.instance);
            put(trace.flags);
            put(trace.x);
            put(trace.y);
            put(trace.result);
            if (active_cell) {
                put(trace.tx);
                put(trace.ty);
                put(trace.xlo);
                put(trace.xhi);
                put(trace.ylo);
                put(trace.yhi);
            }
            const auto size = cursor - row.data();
            if (::write(fd_, row.data(), size) == size) ++accepted;
            else ++lost;
        }
    }

    void stop() noexcept {
        if (fd_ >= 0) ::close(fd_);
        fd_ = -1;
    }

    std::uint64_t accepted = 0, lost = 0;

private:
    int fd_ = -1;
};
}
#endif
