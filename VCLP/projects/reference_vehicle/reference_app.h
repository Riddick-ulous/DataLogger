#ifndef VCLP_REFERENCE_APP_H
#define VCLP_REFERENCE_APP_H

#include "vclp_abi.h"
#include "sdk/include/vclp_can.h"
#include "reference_tokens.h"
#include <math.h>

typedef struct {
    uint32_t input, output, peer, gain, can_id, period_ns;
    uint8_t bus;
} reference_binding;

static inline vclp_status_t reference_lifecycle(vclp_ctx_t* ctx) {
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_FAULT;
}

static inline vclp_status_t reference_step(vclp_ctx_t* ctx, const reference_binding* binding,
                                          uint32_t generation, uint32_t* sequence,
                                          double (*compute)(double, double)) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t input = {0}, peer = {0}, out = {0};
    const uint64_t now = api->now_ns(ctx);
    const vclp_status_t in_status = api->read(ctx, binding->input, &input);
    const vclp_status_t peer_status = binding->peer ? api->read(ctx, binding->peer, &peer) : VCLP_OK;
    if ((in_status != VCLP_OK && in_status != VCLP_STALE) ||
        (peer_status != VCLP_OK && peer_status != VCLP_STALE))
        return VCLP_FAULT;
    double gain;
    if (api->param_read(ctx, binding->gain, &gain, sizeof(gain)) != VCLP_OK) return VCLP_FAULT;
    const int usable = in_status == VCLP_OK && peer_status == VCLP_OK &&
        input.source_ns <= now && now - input.source_ns <= 120000000ull &&
        (!binding->peer || (peer.source_ns <= now && now - peer.source_ns <= 120000000ull));
    out.type = 10;
    out.generation = generation;
    out.source_ns = now;
    out.source_seq = ++*sequence;
    double result = 0.0;
    if (usable) {
        double physical, dependency;
        memcpy(&physical, &input.bits, sizeof(physical));
        memcpy(&dependency, &peer.bits, sizeof(dependency));
        result = compute(physical, dependency) * gain;
        if (!isfinite(result) || result < -2147483.648 || result > 2147483.647) return VCLP_FAULT;
        out.quality = 1u | ((input.quality | peer.quality) & 64u);
    } else {
        out.quality = 2;  /* Explicit stale/invalid result, no TX request. */
    }
    memcpy(&out.bits, &result, sizeof(result));
    vclp_status_t status = api->publish(ctx, binding->output, &out);
    if (status != VCLP_OK || !usable) return status;

    uint8_t request[VCLP_CAN_TX_BYTES];
    vclp_can_tx_header(request, now, now + binding->period_ns, *sequence, binding->can_id,
                       binding->bus, 8, VCLP_CAN_FDF | VCLP_CAN_BRS, 8, 0);
    const double scaled = result * 1000;
    const int64_t quantized = (int64_t)(scaled + (scaled < 0 ? -0.5 : 0.5));
    vclp_can_store_le(request + 32, (uint32_t)quantized, 4);
    status = api->can_send(ctx, request, sizeof(request));
    /* Link backpressure and bus-off cannot stop healthy application execution. */
    if (status == VCLP_BUSY || status == VCLP_NO_RESOURCE || status == VCLP_TIMEOUT)
        return VCLP_OK;
    return status;
}

#define REFERENCE_APP(INDEX, NAME, COMPUTE)                                               \
    static uint32_t sequence;                                                            \
    static vclp_status_t step(vclp_ctx_t* ctx) {                                           \
        static const reference_binding binding = {                                       \
            REF_INPUT_##INDEX, REF_OUTPUT_##INDEX, REF_PEER_##INDEX, REF_GAIN_##INDEX,     \
            REF_TX_##INDEX, REF_PERIOD_##INDEX, REF_BUS_##INDEX};                         \
        return reference_step(ctx, &binding, 1, &sequence, COMPUTE);                      \
    }                                                                                   \
    static const vclp_task_entry_t task[] = {{REF_TASK_##INDEX, step}};                    \
    const vclp_app_desc_v1_t* reference_##NAME(void) {                                    \
        static const vclp_app_desc_v1_t app = {sizeof(vclp_app_desc_v1_t), 1, 1,           \
            {0x56,0x43,0x4c,0x50,INDEX + 1}, 1, task, reference_lifecycle,                \
            reference_lifecycle, reference_lifecycle, reference_lifecycle};              \
        return &app;                                                                    \
    }
#endif
