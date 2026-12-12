#pragma once

// Host-only recording transport. Keep the queue separate from user capture.
#if defined(__linux__)
#include "core/can/acquisition.hpp"
#include <bit>
#include <cstring>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace vclp::capture {
class HostRawCan {
public:
    ~HostRawCan() { stop(); }

    bool start(const char* fifo) {
        if (fd_ >= 0) return false;
        fd_ = ::open(fifo, O_NOFOLLOW | O_WRONLY | O_NONBLOCK | O_CLOEXEC);
        struct stat info{};
        if (fd_ < 0 || ::fstat(fd_, &info) || !S_ISFIFO(info.st_mode) ||
            ::fcntl(fd_, F_SETPIPE_SZ, 4096) != 4096) {
            stop();
            return false;
        }
        accepted = lost = pending_loss_ = 0;
        return true;
    }

    void publish(const can::Frame& frame, std::array<std::uint8_t, 16> boot,
                 std::uint8_t dlc, std::uint8_t flags) noexcept {
        if (fd_ < 0) return;
        static_assert(std::endian::native == std::endian::little);
        std::array<std::byte, 117> row;
        auto* cursor = row.data();
        const auto put = [&](const auto& field) {
            std::memcpy(cursor, &field, sizeof field);
            cursor += sizeof field;
        };
        put(frame.id);
        put(frame.source_ns);
        put(frame.rx_ns);
        put(frame.sequence);
        put(frame.epoch);
        put(boot);
        put(frame.bus);
        put(frame.length);
        put(dlc);
        put(flags);
        put(frame.quality);
        put(frame.payload);
        put(pending_loss_);
        if (::write(fd_, row.data(), row.size()) == static_cast<ssize_t>(row.size())) {
            ++accepted;
            pending_loss_ = 0;
        } else {
            ++lost;
            if (pending_loss_ < UINT32_MAX) ++pending_loss_;
        }
    }

    void stop() noexcept {
        if (fd_ >= 0) ::close(fd_);
        fd_ = -1;
    }

    std::uint64_t accepted = 0, lost = 0;
    std::uint32_t terminal_loss() const noexcept { return pending_loss_; }

private:
    int fd_ = -1;
    std::uint32_t pending_loss_ = 0;
};
}
#endif
