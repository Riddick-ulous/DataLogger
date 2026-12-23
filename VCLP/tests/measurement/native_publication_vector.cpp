#include "services/capture/host_publication.hpp"

#include <array>
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <fcntl.h>
#include <poll.h>
#include <string>
#include <string_view>
#include <thread>
#include <sys/stat.h>
#include <unistd.h>

int main(int argc, char** argv) {
    if ((argc != 2 && argc != 3) || ::mkfifo(argv[1], 0600)) return 2;
    const bool closed_reader = argc == 3 && std::string_view(argv[2]) == "closed-reader";
    const bool stalled_reader = argc == 3 && std::string_view(argv[2]) == "stalled-reader";
    const int reader = ::open(argv[1], O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (reader < 0) return 3;
    if (stalled_reader && ::fcntl(reader, F_SETPIPE_SZ, 4096) < 0) return 12;
    vclp::capture::HostPublication adapter;
    const std::array selection{vclp::capture::HostPublication::Selection{65535, 7}};
    if (!adapter.start(argv[1], selection, (closed_reader || stalled_reader) ? 1 : 2)) return 4;
    vclp::runtime::SourceIdentity source{};
    for (std::size_t index = 0; index < source.boot.size(); ++index)
        source.boot[index] = static_cast<std::uint8_t>(index);
    source.node = 2; source.core = 3; source.time_domain = 4; source.task = 5;
    vclp::runtime::ParameterRevision revision{};
    for (std::size_t index = 0; index < revision.size(); ++index)
        revision[index] = static_cast<std::uint8_t>(index);
    vclp::runtime::CommitIdentity identity{source, 7, 8, 9, 6, 10, revision};
    vclp::runtime::Output output{65535, {.bits = 0x1122334455667788ULL, .source_ns = 11,
        .source_seq = 12, .epoch = 13, .quality = 0, .type = 7, .generation = 6}};
    if (stalled_reader) {
        for (unsigned index = 0; index < 64; ++index) {
            (void)adapter.publish(std::span(&output, 1), identity);
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        }
        if (adapter.status().lost == 0) return 8;
        const auto began = std::chrono::steady_clock::now();
        adapter.detach();
        if (std::chrono::steady_clock::now() - began > std::chrono::milliseconds(100)) return 9;
        bool finished = false;
        for (unsigned index = 0; index < 4000 && !finished; ++index) {
            finished = adapter.finish_if_ready();
            if (!finished) std::this_thread::sleep_for(std::chrono::milliseconds(1));
        }
        if (!finished || !adapter.status().failed) return 10;
        const auto status = adapter.status();
        adapter.stop();
        ::close(reader);
        ::unlink(argv[1]);
        if (status.lost == 0) return 11;
        std::puts("stalled-reader detached with bounded loss and cleanup");
        return 0;
    }
    if (closed_reader) {
        ::close(reader);
        for (unsigned index = 0; index < 64; ++index)
            (void)adapter.publish(std::span(&output, 1), identity);
        for (unsigned index = 0; index < 100 && !adapter.status().failed; ++index)
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        const auto status = adapter.status();
        adapter.stop();
        ::unlink(argv[1]);
        if (!status.failed || status.lost == 0) return 8;
        std::puts("closed-reader failure contained");
        return 0;
    }
    if (!adapter.publish(std::span(&output, 1), identity)) return 5;
    std::array<std::byte, vclp::capture::HostPublication::block_bytes> bytes{};
    std::size_t read_count = 0;
    while (read_count < bytes.size()) {
        const auto count = ::read(reader, bytes.data() + read_count, bytes.size() - read_count);
        if (count > 0) { read_count += static_cast<std::size_t>(count); continue; }
        if (count < 0 && errno != EAGAIN && errno != EINTR) return 6;
        pollfd state{reader, POLLIN, 0};
        if (::poll(&state, 1, 1000) <= 0) return 7;
    }
    adapter.stop();
    for (const auto byte : bytes) std::printf("%02x", std::to_integer<unsigned>(byte));
    std::putchar('\n');
    ::close(reader);
    ::unlink(argv[1]);
    return 0;
}
