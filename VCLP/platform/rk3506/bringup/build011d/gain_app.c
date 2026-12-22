/* One statically linked VCLP application. Same source for host and Cortex-A7. */
#include "vclp_abi.h"
#include "gain_tokens.h"

_Static_assert(sizeof(vclp_value_t) == 32, "ABI value size");
_Static_assert(offsetof(vclp_value_t, generation) == 28, "ABI value layout");
_Static_assert(sizeof(double) == sizeof(uint64_t), "binary64 required");

static vclp_status_t lifecycle(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    if (!api || api->abi_major != 1 || api->abi_minor < 2 || api->size < sizeof(*api) ||
        !api->read || !api->publish || !api->param_read) return VCLP_INCOMPAT;
    return VCLP_OK;
}

static vclp_status_t step(vclp_ctx_t* ctx) {
    const vclp_status_t compatible = lifecycle(ctx);
    if (compatible != VCLP_OK) return compatible;
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t input;
    vclp_status_t status = api->read(ctx, GAIN_INPUT, &input);
    if (status == VCLP_STALE) return VCLP_OK; /* no output before a usable input */
    if (status != VCLP_OK) return status;
    if (input.type != 10 || input.reserved || input.generation != GAIN_GENERATION ||
        (input.quality & 3u) != 1u) return VCLP_INVALID;
    _Alignas(8) double gain;
    status = api->param_read(ctx, GAIN_PARAMETER, &gain, sizeof(gain));
    if (status != VCLP_OK) return status;
    double value;
    __builtin_memcpy(&value, &input.bits, sizeof(value));
    value *= gain;
    if (!__builtin_isfinite(value)) return VCLP_INVALID;
    __builtin_memcpy(&input.bits, &value, sizeof(value));
    return api->publish(ctx, GAIN_OUTPUT, &input);
}

static const vclp_task_entry_t tasks[] = {{GAIN_TASK, step}};
static const vclp_app_desc_v1_t descriptor = {
    sizeof(vclp_app_desc_v1_t), 1, 2,
    {0x45,0x93,0xde,0x21,0x65,0x6a,0x48,0x4f,0x8e,0x38,0xc0,0x11,0xd0,0x01,0x00,0x01},
    1, tasks, lifecycle, lifecycle, lifecycle, lifecycle
};

const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &descriptor; }
