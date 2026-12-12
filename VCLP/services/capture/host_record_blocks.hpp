#pragma once

// Linux host bridge. Slot indices stay in-process; only complete record
// bytes cross the existing FIFO. The drain worker owns partial writes.
#include <algorithm>
#include <cerrno>
#include <atomic>
#include <chrono>
#include <cstring>
#include <poll.h>
#include <span>
#include <thread>
#include <vector>
#include <unistd.h>

namespace vclp::capture {
class HostRecordBlocks {
public:
    ~HostRecordBlocks() { drain(); }

    void start(int fd, std::size_t width, unsigned depth) {
        width_ = width;
        depth_ = depth;
        storage_.resize(width * depth);
        worker_ = std::thread([this, fd] { consume(fd); });
    }

    bool submit(std::span<const std::byte> row) noexcept {
        const auto head = head_.load(std::memory_order_relaxed);
        const auto used = head - tail_.load(std::memory_order_acquire);
        if (row.size() != width_ || used == depth_ || failed_.load(std::memory_order_acquire))
            return false;
        std::memcpy(slot(head), row.data(), width_);
        high_water = std::max(high_water, static_cast<unsigned>(used + 1));
        head_.store(head + 1, std::memory_order_release);
        return true;
    }

    void drain() noexcept {
        stop_.store(true, std::memory_order_release);
        if (worker_.joinable()) worker_.join();
    }

    std::uint64_t abandoned() const noexcept {
        return head_.load(std::memory_order_acquire) - tail_.load(std::memory_order_acquire);
    }

    unsigned high_water = 0;

private:
    std::byte* slot(std::uint64_t index) noexcept {
        return storage_.data() + (index % depth_) * width_;
    }

    void consume(int fd) noexcept {
        using Clock = std::chrono::steady_clock;
        auto deadline = Clock::time_point::max();
        std::uint64_t tail = 0;
        std::size_t offset = 0;
        for (;;) {
            const bool stopping = stop_.load(std::memory_order_acquire);
            if (stopping && deadline == Clock::time_point::max())
                deadline = Clock::now() + std::chrono::seconds(3);
            if (tail == head_.load(std::memory_order_acquire)) {
                if (stopping) return;
                std::this_thread::sleep_for(std::chrono::microseconds(100));
                continue;
            }
            if (Clock::now() >= deadline) break;
            const auto sent = ::write(fd, slot(tail) + offset, width_ - offset);
            if (sent > 0) {
                offset += sent;
                if (offset == width_) {
                    offset = 0;
                    tail_.store(++tail, std::memory_order_release);
                }
            } else if (sent < 0 && errno == EINTR) {
                continue;
            } else if (sent < 0 && errno == EAGAIN) {
                pollfd wait{fd, POLLOUT, 0};
                ::poll(&wait, 1, 10);
            } else {
                break;
            }
        }
        failed_.store(true, std::memory_order_release);
    }

    std::vector<std::byte> storage_;
    std::size_t width_ = 0;
    unsigned depth_ = 0;
    alignas(64) std::atomic<std::uint64_t> head_{0}, tail_{0};
    std::atomic<bool> stop_{false}, failed_{false};
    std::thread worker_;
};
}
