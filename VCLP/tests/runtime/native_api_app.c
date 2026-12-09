#include "vclp_abi.h"

vclp_status_t native_init(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t value = {0};
    if (!api || api->abi_major != 1 || api->abi_minor < 1 ||
        api->size < offsetof(vclp_api_v1_t, publish) + sizeof(api->publish))
        return VCLP_INCOMPAT;
    return api->publish(ctx, 0x30000, &value) == VCLP_DENIED ? VCLP_OK : VCLP_FAULT;
}

vclp_status_t native_step(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t value, before;
    if (!api || api->read(ctx, 0x40000, &value) != VCLP_STALE ||
        api->read(ctx, 0x30000, &value) != VCLP_OK) return VCLP_FAULT;
    before = value;
    ++value.bits;
    ++value.source_seq;
    if (api->publish(ctx, 0x30000, &value) != VCLP_OK ||
        api->publish(ctx, 0x30001, &value) != VCLP_OK) return VCLP_FAULT;
    if (api->read(ctx, 0x30000, &value) != VCLP_OK || value.bits != before.bits)
        return VCLP_FAULT;
    return VCLP_OK;
}

static const vclp_task_entry_t native_tasks[] = {{9, native_step}};
static const vclp_app_desc_v1_t native_app = {
    sizeof(vclp_app_desc_v1_t), 1, 1, {1}, 1, native_tasks,
    native_init, native_init, native_init, native_init
};

const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &native_app; }
