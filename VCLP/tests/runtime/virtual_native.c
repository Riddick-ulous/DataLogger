#include "vclp_abi.h"
#include <string.h>

static vclp_status_t lifecycle(vclp_ctx_t* ctx) {
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_FAULT;
}

static vclp_status_t step(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t value;
    vclp_status_t status = api->read(ctx, 0x30000, &value);
    if (status == VCLP_STALE) return VCLP_OK;  /* No output until input is usable. */
    if (status != VCLP_OK) return status;
    double gain, derived;
    status = api->param_read(ctx, 0x30002, &gain, sizeof(gain));
    if (status != VCLP_OK) return status;
    memcpy(&derived, &value.bits, sizeof(derived));
    _Alignas(8) double curve, map;
    status = api->param_lookup(ctx, 0x30003, derived, 0., 0, &curve);
    if (status != VCLP_OK) return status;
    status = api->param_lookup(ctx, 0x30004, derived, 1., 1, &map);
    if (status != VCLP_OK) return status;
    derived = derived * gain + curve + map;
    memcpy(&value.bits, &derived, sizeof(derived));
    status = api->publish(ctx, 0x30001, &value);
    if (status != VCLP_OK) return status;
    const uint8_t types[] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12};
    for (unsigned i = 0; i < sizeof(types); ++i) {
        value.type = types[i];
        value.bits = value.source_seq % 100;
        if (value.type == 9) {
            float sequence = (float)value.bits;
            uint32_t bits;
            memcpy(&bits, &sequence, sizeof(bits));
            value.bits = bits;
        } else if (value.type == 11) {
            value.bits &= 1;
        }
        status = api->publish(ctx, 0x30005 + i, &value);
        if (status != VCLP_OK) return status;
    }
    value.type = 5;
    for (unsigned offset = 0; offset < 1012; ++offset) {
        value.bits = (uint32_t)(value.source_seq + offset);
        status = api->publish(ctx, 0x30011 + offset, &value);
        if (status != VCLP_OK) return status;
    }
    return VCLP_OK;
}

static const vclp_task_entry_t tasks[] = {{9, step}};
static const vclp_app_desc_v1_t app = {
    sizeof(vclp_app_desc_v1_t), 1, 1, {1}, 1, tasks,
    lifecycle, lifecycle, lifecycle, lifecycle
};

const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &app; }

vclp_status_t virtual_slow_step(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t value;
    vclp_status_t status = api->read(ctx, 0x30000, &value);
    if (status != VCLP_OK) return status;
    value.type = 5;
    value.bits = value.source_seq;
    return api->publish(ctx, 0x30010, &value);
}


static vclp_status_t peer_group_step(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t left, right;
    const vclp_status_t first = api->read(ctx, 0x30000, &left);
    const vclp_status_t second = api->read(ctx, 0x30405, &right);
    if (first == VCLP_STALE && second == VCLP_STALE) return VCLP_OK;
    if (first != VCLP_OK || second != VCLP_OK || left.source_seq != right.source_seq ||
        left.epoch != right.epoch || right.source_ns != left.source_ns + 1)
        return VCLP_FAULT;
    double sum, rhs;
    memcpy(&sum, &left.bits, sizeof(sum));
    memcpy(&rhs, &right.bits, sizeof(rhs));
    sum += rhs;
    memcpy(&left.bits, &sum, sizeof(sum));
    return api->publish(ctx, 0x30001, &left);
}

static const vclp_task_entry_t peer_tasks[] = {{9, peer_group_step}};
static const vclp_app_desc_v1_t peer_app = {
    sizeof(vclp_app_desc_v1_t), 1, 1, {1}, 1, peer_tasks,
    lifecycle, lifecycle, lifecycle, lifecycle
};

const vclp_app_desc_v1_t* virtual_peer_group_app(void) { return &peer_app; }

/* Host fixture's declared eight-byte persistent state region. */
static uint64_t state_counter;

uint64_t virtual_state_read(void) { return state_counter; }
void virtual_state_restore(uint64_t value) { state_counter = value; }

static vclp_status_t state_init(vclp_ctx_t* ctx) {
    state_counter = 0;
    return lifecycle(ctx);
}

static vclp_status_t state_step(vclp_ctx_t* ctx) {
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t value;
    vclp_status_t status = api->read(ctx, 0x30000, &value);
    if (status != VCLP_OK) return status;
    const double output = (double)++state_counter;
    memcpy(&value.bits, &output, sizeof(output));
    return api->publish(ctx, 0x30001, &value);
}

static const vclp_task_entry_t state_tasks[] = {{9, state_step}};
static const vclp_app_desc_v1_t state_app = {
    sizeof(vclp_app_desc_v1_t), 1, 1, {7}, 1, state_tasks,
    state_init, lifecycle, lifecycle, lifecycle
};

const vclp_app_desc_v1_t* virtual_state_app(void) { return &state_app; }
