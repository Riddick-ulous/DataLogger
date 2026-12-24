#include "core/runtime/store_receiver.hpp"

#include <chrono>
#include <cstdio>
#include <vector>

int main() {
    using namespace vclp::runtime;
    constexpr unsigned channels = 1024;
    constexpr unsigned iterations = 1000;
    vclp::signal_store::Store store(channels);
    for (unsigned index = 0; index < channels; ++index)
        if (!store.configure(index, 1, 5)) return 2;

    BatchRing ring(2, channels);
    StoreReceiver receiver(store, ring, 1, 3);
    std::vector<Output> values(channels);
    for (unsigned index = 0; index < channels; ++index) {
        values[index] = {static_cast<std::uint16_t>(index),
                         {.bits = index, .source_seq = 1, .quality = 1,
                          .type = 5, .generation = 3}};
    }

    const auto start = std::chrono::steady_clock::now();
    for (unsigned sequence = 1; sequence <= iterations; ++sequence) {
        for (auto& output : values) output.value.source_seq = sequence;
        if (!ring.submit(values) ||
            receiver.receive([](std::span<const Output>) noexcept {}) != VCLP_OK)
            return 3;
    }
    const auto finish = std::chrono::steady_clock::now();
    const auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(finish - start).count();
    std::printf("channels=%u commits=%u values=%u wall_ns=%lld\n", channels, iterations,
                channels * iterations, static_cast<long long>(elapsed));
}
