/* One test application instance, not a production or multi-instance app. */
#include "contracts/abi/vclp_abi.h"
#include "vclp/functions/conditioning.h"
#include "vclp/functions/math.h"
#include <string.h>

/* Fixed fixture binding tokens; both sensor sources share the admitted clock
 * domain 9, epoch from the independent clock observation, and unit ID 1.
 * Fixture source sequences start at 1. No input metadata is fabricated. */
static vclp_fn_fallback_f64_t state;
static vclp_status_t lifecycle(vclp_ctx_t *ctx) {
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_FAULT;
}
static vclp_status_t init(vclp_ctx_t *ctx) {
    const vclp_fn_fallback_config_f64_t cfg = {
        .source = {1, 2}, .unit_id = 1, .max_age_ns = 100,
        .recovery_samples = 2, .policy = VCLP_FN_FALLBACK_REJECT,
        .return_mode = VCLP_FN_RETURN_AUTO,
        .reject_mask = VCLP_FN_Q_GAP | VCLP_FN_Q_RANGE
    };
    return lifecycle(ctx) == VCLP_OK && vclp_fn_fallback_init_f64(&state, &cfg) == VCLP_FN_OK
        ? VCLP_OK : VCLP_FAULT;
}
static vclp_status_t start(vclp_ctx_t *ctx) {
    return lifecycle(ctx) == VCLP_OK && vclp_fn_fallback_reset_f64(&state) == VCLP_FN_OK
        ? VCLP_OK : VCLP_FAULT;
}
static vclp_status_t sample(const vclp_api_v1_t *api, vclp_ctx_t *ctx,
                           uint32_t slot, vclp_value_t *raw, vclp_fn_observation_f64_t *obs) {
    vclp_status_t rc = api->read(ctx, 0x30000u + slot, raw);
    if (rc != VCLP_OK && rc != VCLP_STALE) return rc;
    if (raw->type != 10u) return VCLP_INCOMPAT;
    memcpy(&obs->value, &raw->bits, sizeof(obs->value));
    obs->meta = (vclp_fn_observation_meta_t){
        .source_ns = raw->source_ns, .source_seq = raw->source_seq,
        .epoch = raw->epoch, .generation = raw->generation, .domain = 9,
        .source_id = slot + 1, .unit_id = 1, .quality = raw->quality,
        /* Only this fixture's explicit nonzero source sequence convention. */
        .received = (uint8_t)(rc == VCLP_OK || raw->source_seq != 0)
    };
    return VCLP_OK;
}
static vclp_status_t step(vclp_ctx_t *ctx) {
    const vclp_api_v1_t *api = vclp_get_api_v1(ctx);
    if (!api) return VCLP_FAULT;
    vclp_value_t raw[2] = {{0}}, clock_raw = {0};
    vclp_fn_observation_f64_t obs[2] = {{0}};
    vclp_status_t rc = api->read(ctx, 0x30002, &clock_raw);
    if (rc == VCLP_STALE) return VCLP_OK;
    if (rc != VCLP_OK) return rc;
    if (clock_raw.type != 5 || clock_raw.bits != clock_raw.epoch || clock_raw.quality != VCLP_FN_Q_VALID)
        return VCLP_INVALID;
    for (uint32_t i = 0; i < 2; ++i) {
        rc = sample(api, ctx, i, &raw[i], &obs[i]);
        if (rc != VCLP_OK) return rc;
    }
    const vclp_fn_quality_clock_t clock = {api->now_ns(ctx), 9, clock_raw.epoch, 1};
    vclp_fn_fallback_f64_t next = state;
    vclp_fn_selection_f64_t selection;
    if (vclp_fn_fallback_step_f64(&next, &obs[0], &obs[1], &clock, 0, &selection) != VCLP_FN_OK)
        return VCLP_FAULT;
    /* Raw primary is an independent, unchanged native observation. The test
     * fixture publishes each sensor sample once, never a repeated hold. */
    if (obs[0].meta.received) {
        rc = api->publish(ctx, 0x30003, &raw[0]);
        if (rc != VCLP_OK) return rc;
    }
    if (selection.has_value) {
        double gain, offset, corrected;
        rc = api->param_read(ctx, 0x30006, &gain, sizeof(gain));
        if (rc != VCLP_OK) return rc;
        rc = api->param_read(ctx, 0x30007, &offset, sizeof(offset));
        if (rc != VCLP_OK) return rc;
        if (vclp_fn_gain_offset_f64(selection.selected.value, gain, offset, &corrected) != VCLP_FN_OK)
            return VCLP_INVALID;
        vclp_value_t value = raw[selection.selected.meta.source_id - 1];
        value.quality = selection.effective_quality;
        memcpy(&value.bits, &corrected, sizeof(corrected));
        rc = api->publish(ctx, 0x30004, &value);
        if (rc != VCLP_OK) return rc;
        value.bits = selection.selected.meta.source_id;
        value.type = 5;
        rc = api->publish(ctx, 0x30005, &value);
        if (rc != VCLP_OK) return rc;
    }
    /* Commit only after native publish calls succeed. This is not a rollback
     * mechanism for a later scheduler deadline or ring submission failure. */
    state = next;
    return VCLP_OK;
}
static const vclp_task_entry_t tasks[] = {{9, step}};
static const vclp_app_desc_v1_t app = {
    sizeof(vclp_app_desc_v1_t), 1, 1, {16}, 1, tasks, init, start, lifecycle, lifecycle
};
const vclp_app_desc_v1_t *vclp_get_app_v1(void) { return &app; }
