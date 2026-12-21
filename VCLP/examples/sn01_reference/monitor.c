#include "vclp_abi.h"
#include "project_tokens.h"
#include <string.h>

static vclp_status_t lifecycle(vclp_ctx_t* ctx) {
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_FAULT;
}

static vclp_status_t step(vclp_ctx_t* ctx) {
    static uint32_t sequence;
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t input = {0}, output = {0};
    double demand, load;
    const vclp_status_t read = api->read(ctx, PROJECT_OUTPUT, &input);
    if (read != VCLP_OK && read != VCLP_STALE) return read;
    memcpy(&demand, &input.bits, sizeof(demand));
    if (api->param_lookup(ctx, PROJECT_MAP, demand, 1, PROJECT_LOOKUP_INSTANCE, &load) != VCLP_OK)
        return VCLP_INVALID;
    memcpy(&output.bits, &load, sizeof(load));
    output.source_ns = api->now_ns(ctx);
    output.source_seq = ++sequence;
    output.generation = 1;
    output.type = 10;
    output.quality = input.quality;
    if (api->publish(ctx, PROJECT_AUX_1, &output) != VCLP_OK) return VCLP_INVALID;
    output.bits = load > 10;
    output.type = 11;
    return api->publish(ctx, PROJECT_TRIGGER, &output);
}

static const vclp_task_entry_t tasks[] = {{PROJECT_TASK_ID, step}};
static const vclp_app_desc_v1_t descriptor = {
    sizeof(vclp_app_desc_v1_t), 1, 2, {0x53,0x4e,0x30,0x31,0x02}, 1, tasks,
    lifecycle, lifecycle, lifecycle, lifecycle
};

const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &descriptor; }
