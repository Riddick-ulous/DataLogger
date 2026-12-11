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

vclp_status_t native_parameter_probe(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    uint32_t first = 0, second = 0;
    if (api->param_read(ctx, 0x30000, &first, sizeof(first)) != VCLP_OK ||
        api->param_read(ctx, 0x30000, &second, sizeof(second)) != VCLP_OK ||
        first != second) return VCLP_FAULT;
    vclp_value_t result = {0};
    result.bits = first;
    result.type = 5;
    result.quality = 1;
    result.generation = 3;
    return api->publish(ctx, 0x30001, &result);
}

vclp_status_t native_map_probe(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    if (!api || api->abi_minor < 2 || api->size < sizeof(*api)) return VCLP_INCOMPAT;
    _Alignas(8) double out = -1.;
    if (api->param_lookup(ctx, 0x30000, 1., 11., 0, &out) || out != 5.)
        return VCLP_FAULT;
    if (api->param_lookup(ctx, 0x30000, -1., 12., 0, &out) || out != 4.)
        return VCLP_FAULT;
    if (api->param_lookup(ctx, 0x30000, 0x1p201, 12., 0, &out) != VCLP_INVALID || out != 4.)
        return VCLP_FAULT;
    if (api->param_part(ctx, 0x30000, 3, 1, 1, &out, sizeof(out)) || out != 20.)
        return VCLP_FAULT;
    if (api->param_lookup(ctx, 0x20000, 1., 11., 0, &out) != VCLP_STALE || out != 20.)
        return VCLP_FAULT;
    return VCLP_OK;
}

vclp_status_t native_curve_probe(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    const double input[] = {-1., 0., 2., 4., 6., 8.};
    const double expected[] = {-2., 0., 4., 6., 8., 10.};
    _Alignas(8) double out = 0.;
    for (unsigned i = 0; i < sizeof(input) / sizeof(input[0]); ++i)
        if (api->param_lookup(ctx, 0x30000, input[i], 0., 0, &out) || out != expected[i])
            return VCLP_FAULT;
    if (api->param_lookup(ctx, 0x30000, 2., 0., 0, &out) != VCLP_NO_RESOURCE || out != 10.)
        return VCLP_FAULT;
    if (api->param_part(ctx, 0x30000, 1, 0, 0, &out, 7) != VCLP_INVALID || out != 10.)
        return VCLP_FAULT;
    unsigned char bytes[80];
    if (api->param_part(ctx, 0x30000, 4, 0, 0, bytes, sizeof(bytes)) != VCLP_OK)
        return VCLP_FAULT;
    if (api->param_part(ctx, 0x30000, 4, 0, 0, bytes, sizeof(bytes)) != VCLP_NO_RESOURCE)
        return VCLP_FAULT;
    return VCLP_OK;
}

static vclp_status_t replacement_step(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t value = {0};
    if (!api || api->abi_minor < 2) return VCLP_INCOMPAT;
    value.bits = 128;
    value.type = 5;
    value.generation = 4;
    value.quality = 1;
    return api->publish(ctx, 0x40001, &value);
}

static const vclp_task_entry_t replacement_tasks[] = {{9, replacement_step}};
static const vclp_app_desc_v1_t replacement = {
    sizeof(vclp_app_desc_v1_t), 1, 2, {2}, 1, replacement_tasks,
    native_init, native_init, native_init, native_init
};
const vclp_app_desc_v1_t* replacement_app(void) { return &replacement; }

vclp_status_t fanout_step(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t input;
    if (api->read(ctx, 0x30000, &input) != VCLP_OK) return VCLP_FAULT;
    for (uint32_t slot = 1; slot <= 512; ++slot) {
        vclp_value_t value = input;
        value.bits = input.bits + slot;
        const vclp_status_t status = api->publish(ctx, 0x30000 + slot, &value);
        if (status != VCLP_OK) return status;
    }
    return VCLP_OK;
}

static volatile double lookup_checksum;

double lookup_cost_checksum(void) { return lookup_checksum; }

static vclp_status_t lookup_cost_run(vclp_ctx_t* ctx, int measured) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    uint32_t state = (uint32_t)api->now_ns(ctx);
    const int pseudorandom = state & 1;
    double sum = 0.;
    for (unsigned i = 0; i < 16; ++i) {
        state = pseudorandom ? state * 1664525u + 1013904223u : state + 1u;
        const double x = (double)((state >> (pseudorandom ? 16 : 0)) & 127u) / 2.0;
        const double y = (double)((state >> (pseudorandom ? 22 : 4)) & 63u);
        const double expected = (x > 63. ? 63. : x) + y;
        _Alignas(8) double out = expected;
        if (measured && (api->param_lookup(ctx, 0x30000, x, y, 0, &out) || out != expected))
            return VCLP_FAULT;
        sum += out;
    }
    lookup_checksum = lookup_checksum + sum;
    return VCLP_OK;
}

vclp_status_t lookup_cost_step(vclp_ctx_t* ctx) { return lookup_cost_run(ctx, 1); }
vclp_status_t lookup_cost_baseline(vclp_ctx_t* ctx) { return lookup_cost_run(ctx, 0); }

static vclp_status_t paced_outputs(vclp_ctx_t* ctx, uint32_t count) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t input;
    if (api->read(ctx, 0x30000, &input) != VCLP_OK) return VCLP_FAULT;
    const uint32_t first = input.bits >> 32;
    const uint32_t sequence = (uint32_t)input.bits;
    for (uint32_t slot = first; slot < first + count; ++slot) {
        vclp_value_t output = input;
        output.type = 5;
        output.bits = sequence + slot;
        const vclp_status_t status = api->publish(ctx, 0x30000 + slot, &output);
        if (status != VCLP_OK) return status;
    }
    return VCLP_OK;
}

vclp_status_t paced_fanout_step(vclp_ctx_t* ctx) {
    return paced_outputs(ctx, 512);
}

vclp_status_t paced_capacity_step(vclp_ctx_t* ctx) {
    return paced_outputs(ctx, 32768);
}
