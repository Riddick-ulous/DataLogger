#include "core/runtime/host.hpp"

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
}
