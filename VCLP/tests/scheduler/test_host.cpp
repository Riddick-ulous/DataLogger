#include "core/scheduler/host.hpp"

#include <cassert>
#include <cstdint>
#include <stdexcept>

struct vclp_ctx { unsigned calls = 0; };

static vclp_status_t step(vclp_ctx_t* context) {
    ++context->calls;
    return VCLP_OK;
}

int main() {
    using namespace vclp::scheduler;
    vclp_ctx_t high, low, other;
    HostScheduler scheduler(100);
    scheduler.add({1, 0, 10, 500, 0, 200, 150, step, &high});
    scheduler.add({2, 0, 1, 500, 0, 200, 100, step, &low});
    scheduler.add({3, 1, 1, 500, 100, 200, 10, step, &other});
    const auto& releases = scheduler.run_until(200);
    assert(releases.size() == 3);
    assert(releases[0].task_id == 1 && releases[0].scheduled_ns == 100);
    assert(releases[1].task_id == 2 && releases[1].start_ns == 250);
    assert(releases[1].deadline_missed && !releases[1].skipped);
    assert(releases[2].task_id == 3 && releases[2].core == 1);
    assert(high.calls == 1 && low.calls == 1 && other.calls == 1);
    assert(scheduler.run_until(200).size() == 3);
    assert(scheduler.run_until(600).size() == 5);
    assert(releases[3].task_id == 1 && releases[3].scheduled_ns == 600);
    assert(releases[4].task_id == 2 && releases[4].scheduled_ns == 600);
    assert(releases[4].deadline_missed && !releases[4].skipped);
    assert(high.calls == 2 && low.calls == 2);
    try { scheduler.add({1, 2, 1, 500, 0, 200, 0, step, &other}); assert(false); }
    catch (const std::invalid_argument&) {}
    try { scheduler.run_until(599); assert(false); }
    catch (const std::invalid_argument&) {}
    HostScheduler overloaded;
    vclp_ctx_t first, second;
    overloaded.add({4, 0, 10, 500, 0, 100, 300, step, &first});
    overloaded.add({5, 0, 1, 500, 0, 100, 10, step, &second});
    const auto& late = overloaded.run_until(0);
    assert(late.size() == 2 && late[1].skipped && late[1].status == VCLP_TIMEOUT);
    assert(first.calls == 1 && second.calls == 0);
}
