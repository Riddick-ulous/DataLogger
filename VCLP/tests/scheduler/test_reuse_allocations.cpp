#include "core/scheduler/host.hpp"

#include <cstdlib>
#include <cstdio>
#include <new>

namespace {
std::size_t allocations = 0;
struct Context {};
vclp_status_t step(vclp_ctx_t*) { return VCLP_OK; }
void check(bool value) { if (!value) std::abort(); }
}

void* operator new(std::size_t size) {
    ++allocations;
    if (void* memory = std::malloc(size)) return memory;
    throw std::bad_alloc();
}
void* operator new[](std::size_t size) {
    ++allocations;
    if (void* memory = std::malloc(size)) return memory;
    throw std::bad_alloc();
}
void operator delete(void* memory) noexcept { std::free(memory); }
void operator delete[](void* memory) noexcept { std::free(memory); }
void operator delete(void* memory, std::size_t) noexcept { std::free(memory); }
void operator delete[](void* memory, std::size_t) noexcept { std::free(memory); }

int main() {
    using vclp::scheduler::HostScheduler;
    Context first, second;
    HostScheduler scheduler;
    scheduler.add({1, 0, 1, 100, 0, 100, 0, step,
                   reinterpret_cast<vclp_ctx_t*>(&first)});
    scheduler.add({2, 1, 1, 200, 0, 200, 0, step,
                   reinterpret_cast<vclp_ctx_t*>(&second)});

    const auto before_warmup = allocations;
    const auto& warm = scheduler.run_until(1'000);
    check(warm.size() == 17);
    const auto scratch_bytes = scheduler.scratch_capacity_bytes();
    check(scratch_bytes > 0);
    const auto warmup_allocations = allocations - before_warmup;
    scheduler.clear_release_history();

    const auto before = allocations;
    for (std::uint64_t end = 1'100; end <= 11'000; end += 100) {
        const auto& releases = scheduler.run_until(end);
        check(!releases.empty());
        scheduler.clear_release_history();
    }
    check(allocations == before);
    check(scheduler.scratch_capacity_bytes() == scratch_bytes);
    const auto history_bytes = scheduler.releases().capacity() * sizeof(vclp::scheduler::Release);
    std::printf("warmup_allocations=%zu recurring_allocations=0 iterations=100 scratch_bytes=%zu history_capacity_bytes=%zu\n",
                warmup_allocations, scratch_bytes, history_bytes);
}
