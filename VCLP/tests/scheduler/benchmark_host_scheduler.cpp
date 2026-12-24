#include "core/scheduler/host.hpp"

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <new>

std::size_t allocation_count = 0;
void* operator new(std::size_t size) {
    ++allocation_count;
    if (void* memory = std::malloc(size)) return memory;
    throw std::bad_alloc();
}
void* operator new[](std::size_t size) {
    ++allocation_count;
    if (void* memory = std::malloc(size)) return memory;
    throw std::bad_alloc();
}
void operator delete(void* memory) noexcept { std::free(memory); }
void operator delete[](void* memory) noexcept { std::free(memory); }
void operator delete(void* memory, std::size_t) noexcept { std::free(memory); }
void operator delete[](void* memory, std::size_t) noexcept { std::free(memory); }

namespace {
struct Context {};
vclp_status_t step(vclp_ctx_t*) { return VCLP_OK; }
}

int main() {
    using namespace vclp::scheduler;
    constexpr std::uint64_t period_ns = 500'000;
    constexpr unsigned iterations = 20'000;
    Context contexts[4]{};
    HostScheduler scheduler;
    for (unsigned index = 0; index < 4; ++index) {
        scheduler.add({index + 1, static_cast<std::uint8_t>(index), 1,
                       period_ns, 0, period_ns, 0, step,
                       reinterpret_cast<vclp_ctx_t*>(&contexts[index])});
    }

    auto next = std::chrono::steady_clock::now();
    const auto begin = next;
    std::size_t release_count = 0;
    const auto allocations_before = allocation_count;
    for (unsigned index = 0; index < iterations; ++index) {
        next += std::chrono::nanoseconds(period_ns);
        const auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(next - begin);
        release_count += scheduler.run_until(static_cast<std::uint64_t>(elapsed.count())).size();
        scheduler.clear_release_history();
    }
    const auto finish = std::chrono::steady_clock::now();
    const auto wall_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(finish - begin).count();
    std::printf("tasks=4 period_ns=%llu iterations=%u releases=%zu wall_ns=%lld heap_allocations=%zu\n",
                static_cast<unsigned long long>(period_ns), iterations, release_count,
                static_cast<long long>(wall_ns), allocation_count - allocations_before);
}
