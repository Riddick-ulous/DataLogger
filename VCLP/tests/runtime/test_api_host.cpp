#include "core/runtime/host.hpp"
#include "core/lifecycle/host.hpp"
#include "core/runtime/store_receiver.hpp"
#include "core/scheduler/host.hpp"

#include <cstdlib>

extern "C" vclp_status_t native_init(vclp_ctx_t*);
extern "C" vclp_status_t native_step(vclp_ctx_t*);

static void check(bool result) { if (!result) std::abort(); }

int main() {
    using namespace vclp::runtime;
    vclp::signal_store::Store store(2);
    check(store.configure(0, 1, 5));
    check(store.publish(0, 1, {.bits = 42, .source_seq = 1, .generation = 3,
                               .quality = 1, .type = 5}));
    BatchRing ring(2, 65);
    HostContext context(3, {{0x30000, 5, true, true}, {0x30001, 5, false, true}},
                        store, ring, {.inputs = 1, .outputs = 65, .attempts = 2});
    check(vclp_get_api_v1(context.opaque()) == nullptr);
    check(context.invoke(native_init, Phase::lifecycle, 0) == VCLP_OK);
    check(context.invoke(native_step, Phase::step, 1, false) == VCLP_TIMEOUT);
    const auto fail_read = [](std::span<const Output>) { std::abort(); };
    check(!ring.consume(fail_read));
    check(context.invoke(native_step, Phase::step, 2) == VCLP_OK);
    check(context.invoke(native_step, Phase::step, 3) == VCLP_OK);
    check(context.invoke(native_step, Phase::step, 4) == VCLP_NO_RESOURCE);
    const auto expect_batch = [](std::span<const Output> batch) {
        check(batch.size() == 2 && batch[0].slot == 0 && batch[1].slot == 1);
        check(batch[0].value.bits == 43 && batch[1].value.bits == 43);
    };
    check(ring.consume(expect_batch));
    check(context.invoke(native_step, Phase::step, 5) == VCLP_OK);
    check(ring.consume(expect_batch));
    check(ring.consume(expect_batch));
    check(!ring.consume(fail_read));
    HostContext limited(3, {{0x30000, 5, true, true}, {0x30001, 5, false, true}},
                        store, ring, {.inputs = 1, .outputs = 2, .attempts = 1});
    check(limited.invoke(native_step, Phase::step, 6) == VCLP_FAULT);
    check(!ring.consume(fail_read));
    vclp::lifecycle::HostApp app(vclp_get_app_v1(), context.opaque(), HostContext::lifecycle_hook);
    check(app.init() == VCLP_OK && app.start() == VCLP_OK);
    vclp::scheduler::HostScheduler scheduler;
    scheduler.add({9, 0, 1, 500, 0, 300, 100, nullptr,
                   reinterpret_cast<vclp_ctx_t*>(&app), nullptr,
                   [](vclp_ctx_t* runner, std::uint32_t task, std::uint64_t start, bool commit) noexcept {
                       return reinterpret_cast<vclp::lifecycle::HostApp*>(runner)->step(task, start, commit);
                   }});
    const auto& releases = scheduler.run_until(500);
    check(releases.size() == 2 && releases.back().status == VCLP_OK);
    check(store.configure(1, 1, 5));
    StoreReceiver receiver(store, ring, 1, 3);
    const auto observe_commit = [&](std::span<const Output> batch) noexcept {
        expect_batch(batch);
        vclp::signal_store::Value first, second;
        check(store.read(0, first) && store.read(1, second));
        check(first.bits == 43 && second.bits == 43);
    };
    check(receiver.receive(observe_commit) == VCLP_OK);
    check(receiver.receive(observe_commit) == VCLP_INVALID);  // repeated source sequence
    const Output bad[] = {
        {0, {.bits = 44, .source_seq = 3, .quality = 1, .type = 5, .generation = 3}},
        {1, {.bits = 44, .source_seq = 3, .quality = 1, .type = 6, .generation = 3}}
    };
    check(ring.submit(bad) && receiver.receive(observe_commit) == VCLP_INVALID);
    vclp::signal_store::Value last;
    check(store.read(0, last) && last.bits == 43);
    check(app.stop() == VCLP_OK && app.shutdown() == VCLP_OK && app.unload() == VCLP_OK);
}
