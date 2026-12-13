#include "core/runtime/host.hpp"
#include "sdk/include/vclp_can.h"
#include <cassert>

using namespace vclp;
static std::uint8_t bytes[VCLP_CAN_TX_BYTES];
static vclp_status_t observed;

static vclp_status_t submit_then_fail(vclp_ctx_t* ctx) {
    observed = vclp_get_api_v1(ctx)->can_send(ctx, bytes, sizeof(bytes));
    return VCLP_FAULT;
}

int main() {
    signal_store::Store store(1);
    runtime::BatchRing ring(1, 1);
    const can::TxRoute route{0x123, 0, VCLP_CAN_FDF | VCLP_CAN_BRS};
    can::TxPort port(7, 1, {&route, 1});
    runtime::HostContext ctx(7, {}, store, ring, {.outputs=1, .can_requests=1});
    assert(ctx.attach_can(port));
    vclp_can_tx_header(bytes, 11, 1000, 42, route.id, route.bus, 9, route.format, 12, 0);
    assert(ctx.invoke(submit_then_fail, runtime::Phase::start, 10) == VCLP_FAULT && observed == VCLP_DENIED);
    assert(ctx.invoke(submit_then_fail, runtime::Phase::step, 11) == VCLP_FAULT && observed == VCLP_OK);
    assert(!ring.consume([](auto) { assert(false); }));
    assert(ctx.invoke(submit_then_fail, runtime::Phase::step, 12) == VCLP_FAULT && observed == VCLP_NO_RESOURCE);
    assert(port.drain(7, [](auto request) {
        assert(request.le(16, 4) == 42 && request.accepted_ns == 11);
    }));
    assert(!port.drain(7, [](auto) { assert(false); }));
    assert(port.submit(8, 11, bytes, sizeof(bytes)) == VCLP_STALE);
    assert(port.submit(7, 1000, bytes, sizeof(bytes)) == VCLP_TIMEOUT);
    bytes[20] = 0x24;
    assert(port.submit(7, 11, bytes, sizeof(bytes)) == VCLP_DENIED);
    bytes[20] = 0x23;
    bytes[95] = 1;
    assert(port.submit(7, 11, bytes, sizeof(bytes)) == VCLP_INVALID);
    bytes[95] = 0;
    port.controller(0, true);
    assert(port.submit(7, 11, bytes, sizeof(bytes)) == VCLP_BUSY);
    port.controller(0, false);
    assert(port.submit(7, 11, bytes, sizeof(bytes)) == VCLP_OK);
    assert(port.drain(8, [](auto) { assert(false); }));
    port.retire();
    assert(port.submit(7, 11, bytes, sizeof(bytes)) == VCLP_STALE);
    assert(port.diagnostics.accepted == 2 && port.diagnostics.full == 1 && port.diagnostics.stale == 3);
}
