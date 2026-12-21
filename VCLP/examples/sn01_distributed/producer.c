#include "vclp_abi.h"
#include "project_tokens.h"
#include <string.h>

static vclp_status_t lifecycle(vclp_ctx_t* ctx) {
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_INVALID;
}

static vclp_status_t publish(vclp_ctx_t* ctx, uint32_t input, uint32_t output, double add) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t row = {0};
    vclp_status_t status = api->read(ctx, input, &row);
    if (status != VCLP_OK) return status;
    double value;
    memcpy(&value, &row.bits, sizeof(value));
    value += add;
    memcpy(&row.bits, &value, sizeof(value));
    return api->publish(ctx, output, &row);
}

static vclp_status_t produce(vclp_ctx_t* ctx) {
    return publish(ctx, PROJECT_INPUT, PROJECT_OUTPUT, 1.0);
}

static vclp_status_t fast(vclp_ctx_t* ctx) {
    return publish(ctx, PROJECT_OUTPUT, PROJECT_FAST, 2.0);
}

static const vclp_task_entry_t tasks[] = {{9, produce}, {32, fast}};
static const vclp_app_desc_v1_t descriptor = {
    sizeof(vclp_app_desc_v1_t), 1, 1, {91}, 2, tasks, lifecycle, lifecycle, lifecycle, lifecycle
};

const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &descriptor; }
