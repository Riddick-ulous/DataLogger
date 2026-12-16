#include "vclp_abi.h"
#include "project_tokens.h"
#include <string.h>

static vclp_status_t lifecycle(vclp_ctx_t* ctx) {
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_FAULT;
}

static vclp_status_t step(vclp_ctx_t* ctx) {
    static uint32_t output_sequence;
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t input = {0}, output = {0};
    double value, gain;
    const vclp_status_t observed = api->read(ctx, PROJECT_INPUT, &input);
    if ((observed != VCLP_OK && observed != VCLP_STALE) ||
        api->param_read(ctx, PROJECT_GAIN, &gain, sizeof(gain)) != VCLP_OK) return VCLP_INVALID;
    memcpy(&value, &input.bits, sizeof(value));
    value *= gain;
    memcpy(&output.bits, &value, sizeof(value));
    output.source_ns = api->now_ns(ctx);
    output.source_seq = ++output_sequence;
    output.generation = 1;
    output.type = 10;
    output.quality = input.quality;
    return api->publish(ctx, PROJECT_OUTPUT, &output);
}

static const vclp_task_entry_t task[] = {{9, step}};
static const vclp_app_desc_v1_t descriptor = {
    sizeof(vclp_app_desc_v1_t), 1, 1, {0x56,0x43,0x4c,0x50,0x50}, 1, task,
    lifecycle, lifecycle, lifecycle, lifecycle
};

const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &descriptor; }
