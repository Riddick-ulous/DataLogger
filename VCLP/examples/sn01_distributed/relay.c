#include "vclp_abi.h"
#include "project_tokens.h"
#include <string.h>

#if PROJECT_TASK_ID == 10
#define INPUT PROJECT_OUTPUT
#define OUTPUT PROJECT_AUX_1
#elif PROJECT_TASK_ID == 11
#define INPUT PROJECT_AUX_1
#define OUTPUT PROJECT_AUX_2
#elif PROJECT_TASK_ID == 12
#define INPUT PROJECT_AUX_2
#define OUTPUT PROJECT_AUX_3
#else
#error Missing relay placement
#endif

static vclp_status_t lifecycle(vclp_ctx_t* ctx) {
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_INVALID;
}

static vclp_status_t step(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t row = {0};
    vclp_status_t status = api->read(ctx, INPUT, &row);
    if (status != VCLP_OK && status != VCLP_STALE) return status;
    double value;
    memcpy(&value, &row.bits, sizeof(value));
#if PROJECT_TASK_ID == 11
    vclp_value_t fast = {0};
    status = api->read(ctx, PROJECT_FAST, &fast);
    if (status != VCLP_OK && status != VCLP_STALE) return status;
    double addition;
    memcpy(&addition, &fast.bits, sizeof(addition));
    value += addition;
    row.quality &= fast.quality;
#endif
    double increment;
    status = api->param_read(ctx, PROJECT_STEP, &increment, sizeof(increment));
    if (status != VCLP_OK && status != VCLP_STALE) return status;
    value += increment;
    memcpy(&row.bits, &value, sizeof(value));
    return api->publish(ctx, OUTPUT, &row);
}

static const vclp_task_entry_t tasks[] = {{PROJECT_TASK_ID, step}};
static const vclp_app_desc_v1_t descriptor = {
    sizeof(vclp_app_desc_v1_t), 1, 1, {92, PROJECT_TASK_ID}, 1, tasks, lifecycle, lifecycle, lifecycle, lifecycle
};

const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &descriptor; }
