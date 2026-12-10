#include <bit>
#include "core/runtime/host.hpp"
#include "core/lifecycle/host.hpp"
#include "core/runtime/store_receiver.hpp"
#include "core/scheduler/host.hpp"
#include "generated_runtime_bindings.hpp"

#include <cstdlib>

extern "C" vclp_status_t native_init(vclp_ctx_t*);
extern "C" vclp_status_t native_step(vclp_ctx_t*);
extern "C" vclp_status_t native_parameter_probe(vclp_ctx_t*);

extern "C" vclp_status_t native_map_probe(vclp_ctx_t*);
extern "C" vclp_status_t native_curve_probe(vclp_ctx_t*);

static void check(bool result) { if (!result) std::abort(); }

static vclp_status_t publish_large(vclp_ctx_t* ctx) {
    const auto* api = vclp_get_api_v1(ctx);
    const vclp_value_t value{.bits = 16, .quality = 1, .type = 5, .generation = 3};
    for (unsigned index = 0; index < 65; ++index)
        if (auto status = api->publish(ctx, 0x30000 + index, &value); status != VCLP_OK)
            return status;
    return VCLP_OK;
}

static vclp_status_t rejected_publish(vclp_ctx_t* ctx) {
    const auto* api = vclp_get_api_v1(ctx);
    const vclp_value_t good{.bits = 16, .quality = 1, .type = 5, .generation = 3};
    check(api->publish(ctx, 0x30001, &good) == VCLP_OK);
    check(api->publish(ctx, 0x30000, &good) == VCLP_DENIED);
    return VCLP_OK;  // A caught publish error still invalidates the batch.
}

int main() {
    using namespace vclp::runtime;
    vclp::signal_store::Store store(2);
    check(store.configure(0, 1, 5));
    check(store.publish(0, 1, {.bits = 42, .source_seq = 1, .generation = 3,
                               .quality = 1, .type = 5}));
    BatchRing ring(2, 65);
    HostContext context(generated_generation, {std::begin(generated_bindings), std::end(generated_bindings)},
                        store, ring, {.inputs = 1, .outputs = 65, .attempts = 2});
    check(vclp_get_api_v1(context.opaque()) == nullptr);
    check(context.invoke(native_init, Phase::init, 0) == VCLP_OK);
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
    HostContext reader_only(3, {{0x30000, 5, true, false}, {0x30001, 5, false, true}},
                            store, ring, {});
    check(reader_only.invoke(rejected_publish, Phase::step, 10) == VCLP_DENIED);
    check(!ring.consume(fail_read));

    vclp::signal_store::Store large_store(65);
    std::vector<Binding> bindings;
    for (unsigned index = 0; index < 65; ++index)
        bindings.push_back({0x30000 + index, 5, false, true});
    try {
        HostContext standard(3, bindings, large_store, ring, {});
        check(false);
    } catch (const std::invalid_argument&) {}
    HostContext large(3, bindings, large_store, ring, {.outputs = 65});
    check(large.invoke(publish_large, Phase::step, 0) == VCLP_OK);
    check(ring.consume([](std::span<const Output> batch) {
        check(batch.size() == 65 && batch.back().slot == 64);
    }));
    BatchRing epoch_ring(2, 1);
    SourceIdentity boot_a{{1}, 10, 1, 0, 9};
    SourceIdentity boot_b{{2}, 10, 1, 0, 9};
    StoreReceiver wrapped(store, epoch_ring, 1, 3, boot_a, UINT64_MAX);
    const auto discard = [](std::span<const Output>, const CommitIdentity&) noexcept {};
    Output record{0, {.bits = 44, .source_seq = 3, .quality = 1, .type = 5, .generation = 3}};
    const auto inject = [&](auto source, auto sequence) {
        check(epoch_ring.submit(std::span{&record, 1}, {source, 1, sequence, 0, 3}));
        return wrapped.receive_commit(discard);
    };
    check(inject(boot_b, UINT64_MAX) == VCLP_STALE);
    check(inject(boot_a, UINT64_MAX) == VCLP_OK);
    ++record.value.source_seq;
    check(inject(boot_a, std::uint64_t{0}) == VCLP_OK);
    ++record.value.source_seq;
    check(inject(boot_a, std::uint64_t{2}) == VCLP_STALE);
    check(inject(boot_a, std::uint64_t{1}) == VCLP_STALE);

    // Rejoin installs a receiver with a known boot and sequence baseline.
    StoreReceiver rejoined(store, epoch_ring, 1, 3, boot_b);
    record.value.epoch = 1;
    record.value.source_seq = 1;
    record.value.quality |= vclp::signal_store::kQualitySourceReset;
    check(epoch_ring.submit(std::span{&record, 1}, {boot_a, 1, 1, 0, 3}));
    check(rejoined.receive_commit(discard) == VCLP_STALE);
    check(epoch_ring.submit(std::span{&record, 1}, {boot_b, 1, 1, 0, 3}));
    check(rejoined.receive_commit(discard) == VCLP_OK);
    // A group baseline is all or nothing and revokes older boot messages.
    BatchRing group_ring(2, 2);
    StoreReceiver group_rx(store, group_ring, 1, 3, boot_a);
    const Output gap_group[] = {
        {0, {.bits = 101, .source_seq = 1, .epoch = 2, .quality = 1, .type = 5, .generation = 3}},
        {1, {.bits = 102, .source_seq = 1, .epoch = 2, .quality = 1, .type = 5, .generation = 3}}
    };
    const std::uint16_t group[] = {0, 1};
    check(group_ring.submit(gap_group, {boot_a, 2, 2, 0, 3}));
    check(group_rx.receive_commit(discard) == VCLP_STALE && !group_rx.synchronized());
    check(!group_rx.install_snapshot(boot_b, 4, group, std::span{gap_group}.first(1)));
    check(!group_rx.synchronized());
    check(group_rx.install_snapshot(boot_b, 4, group, gap_group) && group_rx.synchronized());
    check(store.read(0, last) && last.bits == 101 &&
          (last.quality & vclp::signal_store::kQualitySourceReset));
    check(store.read(1, last) && last.bits == 102);
    check(group_ring.submit(gap_group, {boot_a, 3, 5, 0, 3}));
    check(group_rx.receive_commit(discard) == VCLP_STALE && group_rx.synchronized());
    BatchRing parameter_ring(2, 1);
    HostContext params(3, {{0x30000, 5, false, false, false, false, true},
                           {0x30001, 5, false, true}},
                       store, parameter_ring, {.outputs = 1});
    const ParameterRevision old_revision{1}, new_revision{2};
    const ParameterValue old_value[]{ {0x30000, 5, 42} }, new_value[]{ {0x30000, 5, 99} };
    check(params.prepare_parameters({}, old_revision, old_value) == VCLP_OK);
    check(params.activate_parameters() == VCLP_OK);
    check(params.prepare_parameters(old_revision, new_revision, new_value) == VCLP_OK);
    check(params.invoke(native_parameter_probe, Phase::step, 1) == VCLP_OK);
    check(parameter_ring.consume_commit([&](auto batch, const auto& id) {
        check(batch.size() == 1 && batch[0].value.bits == 42 &&
              id.parameter_revision == old_revision);
    }));
    check(params.abort_parameters() == VCLP_OK);
    check(params.activate_parameters() == VCLP_NOT_FOUND);
    check(params.prepare_parameters({}, new_revision, new_value) == VCLP_STALE);
    check(params.prepare_parameters(old_revision, new_revision, new_value) == VCLP_OK);
    check(params.activate_parameters() == VCLP_OK);
    check(params.invoke(native_parameter_probe, Phase::step, 2) == VCLP_OK);
    check(parameter_ring.consume_commit([&](auto batch, const auto& id) {
        check(batch.size() == 1 && batch[0].value.bits == 99 &&
              id.parameter_revision == new_revision);
    }));
    BatchRing structured_ring(2, 1);
    HostContext structured(3, {{.token = 0x30000, .type = 10, .parameter = true,
                               .structured_kind = 2, .max_x = 2, .max_y = 2}},
                           store, structured_ring, {.outputs = 1});
    std::array<std::uint64_t, 12> image{
        0x0000000200020001ULL, 0x0000002000000002ULL,
        0x0000004000000030ULL, 96,
    };
    const double cells[]{0, 2, 10, 14, 0, 8, 4, 20};
    for (unsigned i = 0; i < 8; ++i) image[4 + i] = std::bit_cast<std::uint64_t>(cells[i]);
    const ParameterValue map[]{ {0x30000, 10, 0, image} };
    check(structured.prepare_parameters({}, old_revision, map) == VCLP_OK);
    check(structured.invoke(native_map_probe, Phase::step, 1) == VCLP_FAULT);
    check(structured.activate_parameters() == VCLP_OK);
    check(structured.invoke(native_map_probe, Phase::step, 2) == VCLP_OK);
    image[5] = image[4];
    check(structured.prepare_parameters(old_revision, new_revision, map) == VCLP_INVALID);
    check(structured.invoke(native_map_probe, Phase::step, 3) == VCLP_OK);

    HostContext traced(3, {{.token = 0x30000, .type = 10, .parameter = true,
                            .structured_kind = 2, .max_x = 2, .max_y = 2, .trace_instance = 3}},
                        store, structured_ring, {.outputs = 1, .trace_records = 1});
    image[5] = std::bit_cast<std::uint64_t>(2.);
    check(traced.prepare_parameters({}, old_revision, map) == VCLP_OK);
    check(traced.activate_parameters() == VCLP_OK);
    const auto trace_probe = [](vclp_ctx_t* ctx) -> vclp_status_t {
        const auto* api = vclp_get_api_v1(ctx);
        LookupTrace sample{{1}, 1., 11., .5, .25, 5., 0, 1, 0, 1, 16, 3};
        sample.xhi = 99;
        check(api->param_trace(ctx, 0x30000, &sample, sizeof(sample)) == VCLP_INVALID);
        sample.xhi = 1;
        check(api->param_trace(ctx, 0x30000, &sample, sizeof(sample)) == VCLP_OK);
        double value;
        check(api->param_lookup(ctx, 0x30000, 1., 11., 3, &value) == VCLP_OK && value == 5.);
        return VCLP_OK;
    };
    check(traced.invoke(trace_probe, Phase::step, 4, false) == VCLP_TIMEOUT);
    check(traced.trace_drops() == 1 && traced.lookup_observations().size() == 1);
    check(traced.lookup_observations()[0].trace.flags == 16 &&
          traced.lookup_observations()[0].ordinal == 0);

    HostContext curved(3, {{.token = 0x30000, .type = 10, .parameter = true,
                            .structured_kind = 1, .max_x = 3, .full_copy = true}},
                       store, structured_ring, {.outputs = 1, .lookups = 6, .parameter_copy_bytes = 80});
    std::array<std::uint64_t, 10> curve{
        0x0000000301010001ULL, 0x0000002000000000ULL, 0x0000003800000000ULL, 80,
    };
    const double knots[]{0., 2., 6., 0., 4., 8.};
    for (unsigned i = 0; i < 6; ++i) curve[4 + i] = std::bit_cast<std::uint64_t>(knots[i]);
    const ParameterValue curve_value[]{ {0x30000, 10, 0, curve} };
    check(curved.prepare_parameters({}, old_revision, curve_value) == VCLP_OK);
    check(curved.activate_parameters() == VCLP_OK);
    check(curved.invoke(native_curve_probe, Phase::step, 5) == VCLP_OK);

}
