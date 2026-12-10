#include <chrono>
#include "core/lifecycle/host.hpp"
#include "core/runtime/store_receiver.hpp"
#include "core/runtime/static_loader.hpp"
#include "core/scheduler/host.hpp"
#include "generated_runtime_bindings.hpp"
#include "services/capture/committed.hpp"

#include <cstdlib>
#include <iomanip>
#include <iostream>

extern "C" const vclp_app_desc_v1_t* replacement_app(void);

extern "C" vclp_status_t fanout_step(vclp_ctx_t*);

static void check(bool result) { if (!result) std::abort(); }

static void export_batch(std::span<const vclp::runtime::Output> values,
                         const vclp::runtime::CommitIdentity& identity) {
    for (const auto& output : values) {
        for (auto byte : identity.source.boot)
            std::cout << std::hex << std::setw(2) << std::setfill('0') << unsigned(byte);
        const auto& v = output.value;
        std::cout << std::dec << ',' << unsigned(identity.source.node) << ','
                  << unsigned(identity.source.core) << ',' << identity.source.task << ','
                  << identity.source.time_domain << ',' << identity.release_sequence << ','
                  << identity.commit_sequence << ',' << identity.dispatch_ns << ','
                  << identity.generation << ',' << identity.capture_dropped_before << ',' << output.slot << ',' << v.bits << ','
                  << v.source_ns << ',' << v.source_seq << ',' << v.epoch << ','
                  << unsigned(v.quality) << ',' << unsigned(v.type) << '\n';
    }
}

// Host-only capacity and publication profile. Each release passes through
// the same native ABI, StoreReceiver and nonblocking Capture queue as the
// normal runtime fixture.
static int run_fanout(bool export_rows) {
    using namespace vclp::runtime;
    using std::chrono::steady_clock;
    constexpr unsigned channels = 32768, fanout = 512;
    const unsigned releases = export_rows ? 20 : 2000;
    vclp::signal_store::Store store(channels);
    for (unsigned slot = 0; slot < channels; ++slot)
        check(store.configure(slot, slot ? 2 : 1, 5));
    check(store.publish(channels - 1, 2, {.bits = 32768, .source_seq = 1,
                                        .generation = 3, .quality = 1, .type = 5}));
    std::vector<Binding> bindings;
    for (unsigned slot = 0; slot <= fanout; ++slot)
        bindings.push_back({0x30000 + slot, 5, slot == 0, slot != 0});
    BatchRing ring(2, fanout);
    const SourceIdentity source{{1}, 10, 1, 0, 9};
    HostContext context(3, bindings, store, ring, {.inputs = 1, .outputs = fanout,
                                                  .attempts = fanout}, source);
    StoreReceiver receiver(store, ring, 2, 3, source);
    vclp::capture::CommittedQueue capture(2, fanout);
    std::size_t recorded = 0;
    std::vector<double> durations;
    durations.reserve(releases);
    const auto start = steady_clock::now();
    for (unsigned seq = 1; seq <= releases; ++seq) {
        const auto begin = steady_clock::now();
        check(store.publish(0, 1, {.bits = seq, .source_ns = seq, .source_seq = seq,
                                  .generation = 3, .quality = 1, .type = 5}));
        check(context.invoke(fanout_step, Phase::step, seq) == VCLP_OK);
        check(receiver.receive_commit([&](auto values, const auto& id) noexcept {
            capture.submit(values, id);
        }) == VCLP_OK);
        check(capture.receive([&](auto rows, const auto& id) {
            check(rows.size() == fanout && id.commit_sequence == seq);
            check(rows.front().value.bits == seq + 1 && rows.back().value.bits == seq + fanout);
            recorded += rows.size();
            if (export_rows) export_batch(rows, id);
        }));
        durations.push_back(std::chrono::duration<double, std::micro>(steady_clock::now() - begin).count());
    }
    const auto elapsed = std::chrono::duration<double>(steady_clock::now() - start).count();
    std::sort(durations.begin(), durations.end());
    auto& report = export_rows ? std::cerr : std::cout;
    report << "{\"store_slots\":" << channels << ",\"native_releases\":" << releases
              << ",\"values_drained\":" << recorded << ",\"capture_rejected\":" << capture.rejected()
              << ",\"seconds\":" << elapsed << ",\"values_per_second\":" << recorded / elapsed
              << ",\"release_p50_us\":" << durations[releases / 2]
              << ",\"release_p99_us\":" << durations[releases * 99 / 100]
              << ",\"release_max_us\":" << durations.back() << "}\n";
    return 0;
}

int main(int argc, char** argv) {
    if (argc == 2) {
        const std::string_view mode(argv[1]);
        if (mode == "--fanout" || mode == "--fanout-export") return run_fanout(mode == "--fanout-export");
    }
    using namespace vclp::runtime;
    vclp::signal_store::Store store(2);
    check(store.configure(0, 1, 5) && store.configure(1, 1, 5));
    check(store.publish(0, 1, {.bits = 42, .source_ns = 101001, .source_seq = 1,
                              .epoch = 7, .generation = 3, .quality = 1, .type = 5}));
    const SourceIdentity source{{0x12, 0x34, 0x56}, 10, 1, 0, 9};
    BatchRing ring(2, 2);
    StaticLoader loader;
    const StaticManifest manifest{generated_generation, 3};
    check(!loader.load({generated_generation, 3, 1, 3}, vclp_get_app_v1(),
                       generated_bindings, store, ring, {.outputs = 2}, source));
    check(loader.load(manifest, vclp_get_app_v1(), generated_bindings, store,
                      ring, {.outputs = 2}, source));
    auto& app = loader.app();
    check(app.init() == VCLP_OK && app.start() == VCLP_OK);
    StoreReceiver receiver(store, ring, 1, 3, source);
    vclp::capture::CommittedQueue capture(1, 2);
    vclp::scheduler::HostScheduler scheduler;
    scheduler.add({9, 0, 1, 500, 0, 300, 100, nullptr,
                   reinterpret_cast<vclp_ctx_t*>(&app), nullptr,
                   [](vclp_ctx_t* state, std::uint32_t task, std::uint64_t start, bool commit) noexcept {
                       return reinterpret_cast<vclp::lifecycle::HostApp*>(state)->step(task, start, commit);
                   }});
    const auto observe = [&](auto values, const CommitIdentity& identity) noexcept {
        capture.submit(values, identity);
    };
    check(scheduler.run_until(0).back().status == VCLP_OK);
    check(receiver.receive_commit(observe) == VCLP_OK);
    // This release stages a value, then misses its commit deadline.
    check(app.step(9, 250, false) == VCLP_TIMEOUT);
    check(receiver.receive_commit(observe) == VCLP_NOT_FOUND);
    check(scheduler.run_until(500).back().status == VCLP_OK);
    check(receiver.receive_commit(observe) == VCLP_OK && capture.rejected() == 1);
    check(capture.receive(export_batch));
    check(scheduler.run_until(1000).back().status == VCLP_OK);
    check(receiver.receive_commit(observe) == VCLP_OK && capture.receive(export_batch));
    check(loader.unload() == VCLP_BUSY);
    StaticLoader candidate;
    auto next = std::vector<Binding>(std::begin(generated_bindings), std::end(generated_bindings));
    for (auto& binding : next) binding.token += 1U << 16;
    BatchRing next_ring(2, 2);
    check(!candidate.load({4, 4, 1, 3}, replacement_app(), next, store, next_ring,
                          {.outputs = 2}, source));
    check(loader.app().state() == vclp::lifecycle::State::running);
    check(candidate.load({4, 4, 1, 2, sizeof(vclp_api_v1_t)}, replacement_app(),
                         next, store, next_ring, {.outputs = 2}, source));
    check(loader.replace_at_boundary(candidate) == VCLP_OK);
    check(loader.app().step(9, 1500) == VCLP_OK);
    check(next_ring.consume_commit([](auto values, const auto& id) {
        check(id.generation == 4 && values.size() == 1 && values[0].value.bits == 128);
    }));
    check(loader.app().stop() == VCLP_OK && loader.app().shutdown() == VCLP_OK &&
          loader.unload() == VCLP_OK);
    check(!loader.load(manifest, vclp_get_app_v1(), generated_bindings, store,
                       ring, {.outputs = 2}, source));
}
