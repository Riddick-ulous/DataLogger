#include "vclp_abi.h"

static vclp_status_t lifecycle_ok(vclp_ctx_t* ctx) {
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_FAULT;
}

static vclp_status_t publish(vclp_ctx_t* ctx, uint32_t generation, uint64_t bits) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t value = {0};
    value.bits = bits;
    value.generation = generation;
    value.type = 5;
    value.quality = 1;
    vclp_value_t retired = {0};
    if (generation > 3 && api->read(ctx, (generation - 1) << 16, &retired) != VCLP_STALE)
        return VCLP_FAULT;
    return api->publish(ctx, (generation << 16) | 1, &value);
}

static vclp_status_t initial(vclp_ctx_t* ctx) { return publish(ctx, 3, 43); }
static vclp_status_t replacement(vclp_ctx_t* ctx) { return publish(ctx, 4, 128); }
static vclp_status_t restored(vclp_ctx_t* ctx) { return publish(ctx, 5, 43); }
static vclp_status_t recovered(vclp_ctx_t* ctx) { return publish(ctx, 7, 43); }
static vclp_status_t fail_start(vclp_ctx_t* ctx) {
    (void)ctx;
    return VCLP_FAULT;
}

static const vclp_task_entry_t tasks[] = {
    {9, initial}, {9, replacement}, {9, restored}, {9, replacement}, {9, recovered}
};
static const vclp_app_desc_v1_t apps[] = {
    {sizeof(vclp_app_desc_v1_t), 1, 1, {1}, 1, tasks, lifecycle_ok, lifecycle_ok, lifecycle_ok, lifecycle_ok},
    {sizeof(vclp_app_desc_v1_t), 1, 2, {2}, 1, tasks + 1, lifecycle_ok, lifecycle_ok, lifecycle_ok, lifecycle_ok},
    {sizeof(vclp_app_desc_v1_t), 1, 1, {1}, 1, tasks + 2, lifecycle_ok, lifecycle_ok, lifecycle_ok, lifecycle_ok},
    {sizeof(vclp_app_desc_v1_t), 1, 2, {3}, 1, tasks + 3, lifecycle_ok, fail_start, lifecycle_ok, lifecycle_ok},
    {sizeof(vclp_app_desc_v1_t), 1, 1, {1}, 1, tasks + 4, lifecycle_ok, lifecycle_ok, lifecycle_ok, lifecycle_ok},
    {sizeof(vclp_app_desc_v1_t), 1, 1, {1}, 1, tasks + 4, lifecycle_ok, fail_start, lifecycle_ok, lifecycle_ok}
};

const vclp_app_desc_v1_t* deployment_app(unsigned index) { return apps + index; }
