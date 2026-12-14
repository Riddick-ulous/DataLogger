#include "core/scheduler/host.hpp"

#include <cstdlib>
#include <cstdint>
#include <stdexcept>

static void check(bool result) { if (!result) std::abort(); }

struct vclp_ctx {
    unsigned calls = 0;
    vclp::scheduler::TaskSnapshot* snapshot = nullptr;
    vclp::signal_store::Store* store = nullptr;
};

static vclp_status_t step(vclp_ctx_t* context) {
    ++context->calls;
    return VCLP_OK;
}

static vclp_status_t check_snapshot(vclp_ctx_t* context) {
    const auto before = context->snapshot->read(0);
    check(before && before->bits == 42 + context->calls && before->source_ns == 100 &&
          before->rx_ns == 110 && before->quality == 3);
    check(!context->snapshot->read(1));  // old deployment
    check(!context->snapshot->read(2));  // outside subscription
    auto update = *before;
    ++update.bits;
    ++update.source_seq;
    check(context->store->publish(0, 1, update));
    check(context->snapshot->read(0)->bits == before->bits);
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
    try { scheduler.add({1, 2, 1, 500, 0, 200, 0, step, &other}); check(false); }
    catch (const std::invalid_argument&) {}
    const auto& releases = scheduler.run_until(200);
    check(releases.size() == 3);
    check(releases[0].task_id == 1 && releases[0].scheduled_ns == 100);
    check(releases[1].task_id == 2 && releases[1].start_ns == 250);
    check(releases[1].deadline_missed && !releases[1].skipped);
    check(releases[2].task_id == 3 && releases[2].core == 1);
    check(high.calls == 1 && low.calls == 1 && other.calls == 1);
    check(scheduler.run_until(200).size() == 3);
    check(scheduler.run_until(600).size() == 5);
    check(releases[3].task_id == 1 && releases[3].scheduled_ns == 600);
    check(releases[4].task_id == 2 && releases[4].scheduled_ns == 600);
    check(releases[4].deadline_missed && !releases[4].skipped);
    check(high.calls == 2 && low.calls == 2);
    try { scheduler.run_until(599); check(false); }
    catch (const std::invalid_argument&) {}
    HostScheduler overloaded;
    vclp_ctx_t first, second;
    overloaded.add({4, 0, 10, 500, 0, 100, 300, step, &first});
    overloaded.add({5, 0, 1, 500, 0, 100, 10, step, &second});
    const auto& late = overloaded.run_until(0);
    check(late.size() == 2 && late[1].skipped && late[1].status == VCLP_TIMEOUT);
    check(first.calls == 1 && second.calls == 0);

    HostScheduler events;
    vclp_ctx_t event, cyclic;
    events.add({11, 0, 1, 500, 100, 400, 0, step, &cyclic});
    events.add_event({10, 0, 5, 400, 0, step, &event, 50, 2, 1});
    check(events.enqueue_event(10, 100) == VCLP_OK);
    check(events.enqueue_event(10, 125) == VCLP_DENIED);
    check(events.enqueue_event(10, 150) == VCLP_NO_RESOURCE);
    const auto& event_trace = events.run_until(100);
    check(event_trace.size() == 2 && event_trace[0].task_id == 10 &&
          event_trace[1].task_id == 11);
    check(events.enqueue_event(10, 150) == VCLP_OK);
    events.run_until(150);
    check(events.enqueue_event(10, 200) == VCLP_DENIED);
    check(events.enqueue_event(10, 1'000'000'100) == VCLP_OK);
    const auto counters = events.event_counters(10);
    check(counters && counters->rate_limited == 2 && counters->queue_full == 1);
    check(event.calls == 2 && cyclic.calls == 1);

    vclp::signal_store::Store store(3);
    for (unsigned slot = 0; slot < 3; ++slot) {
        check(store.configure(slot, 1, 5));
        check(store.publish(slot, 1, {.bits = 42, .source_ns = 100, .rx_ns = 110,
                            .source_seq = 1, .generation = slot == 1 ? 2U : 3U,
                            .quality = 3, .type = 5}));
    }
    TaskSnapshot snapshot(store, 3, {1, 0});
    vclp_ctx_t reader{0, &snapshot, &store};
    HostScheduler snapshots;
    snapshots.add({42, 3, 5, 500, 0, 500, 0, check_snapshot, &reader, &snapshot});
    check(!snapshot.read(0));
    const auto& snapshot_trace = snapshots.run_until(500);
    check(snapshot_trace.size() == 2 && reader.calls == 2 && !snapshot.read(0));
    check(!snapshot.bind_generation(2, 2)); // Unsubscribed.
    check(snapshot.bind_generation(1, 2));
    snapshot.begin();
    check(snapshot.read(0)->generation == 3 && snapshot.read(1)->generation == 2);
    check(!snapshot.bind_generation(1, 4)); // Never rebind an active snapshot.
    snapshot.end();
    check(snapshot.bind_generation(1, 4) && !snapshot.captured(1));
    snapshot.begin();
    check(snapshot.read(0)->generation == 3 && !snapshot.read(1)); // Retired producer.
    snapshot.end();
}
