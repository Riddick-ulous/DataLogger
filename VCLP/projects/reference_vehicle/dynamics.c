#include "reference_app.h"

static double sideslip_proxy(double yaw_rate, double unused) {
    (void)unused;
    return yaw_rate / 10.0;
}

/* Bounded host prelink slots. The state region is owned by Dynamics and
 * accessed by the SIL control owner only between cyclic dispatches. */
static uint32_t state[9];

uint32_t reference_dynamics_state(unsigned generation, const uint32_t* restore) {
    if (restore) state[generation] = *restore;
    return state[generation];
}

static double alternate_proxy(double yaw_rate, double unused) {
    return sideslip_proxy(yaw_rate, unused) * 2.0;
}

static vclp_status_t reject_start(vclp_ctx_t* ctx) {
    (void)ctx;
    return VCLP_FAULT;
}

static vclp_status_t dynamics_step(vclp_ctx_t* ctx, unsigned generation, unsigned variant) {
    const unsigned tag = generation == 1 ? 1 : generation + 4;
    const reference_binding binding = {
        (tag << 16) | (REF_INPUT_0 & 0xffff), (tag << 16) | (REF_OUTPUT_0 & 0xffff), 0,
        (tag << 16) | (REF_GAIN_0 & 0xffff), REF_TX_0, REF_PERIOD_0, REF_BUS_0
    };
    if (generation > 1) {
        vclp_value_t revoked;
        if (vclp_get_api_v1(ctx)->read(ctx, REF_INPUT_0, &revoked) != VCLP_STALE)
            return VCLP_FAULT;
    }
    return reference_step(ctx, &binding, generation, &state[generation],
                          variant == 1 ? alternate_proxy : sideslip_proxy);
}

#define DYNAMICS_SLOT(GENERATION) \
    static vclp_status_t base_##GENERATION(vclp_ctx_t* ctx) { return dynamics_step(ctx, GENERATION, 0); } \
    static vclp_status_t alt_##GENERATION(vclp_ctx_t* ctx) { return dynamics_step(ctx, GENERATION, 1); }
DYNAMICS_SLOT(1)
DYNAMICS_SLOT(2)
DYNAMICS_SLOT(3)
DYNAMICS_SLOT(4)
DYNAMICS_SLOT(5)
DYNAMICS_SLOT(6)
DYNAMICS_SLOT(7)
DYNAMICS_SLOT(8)

#define DYNAMICS_TASK(GENERATION) {{REF_TASK_0, base_##GENERATION}, {REF_TASK_0, alt_##GENERATION}}
static const vclp_task_entry_t tasks[][2] = {
    DYNAMICS_TASK(1), DYNAMICS_TASK(2), DYNAMICS_TASK(3), DYNAMICS_TASK(4),
    DYNAMICS_TASK(5), DYNAMICS_TASK(6), DYNAMICS_TASK(7), DYNAMICS_TASK(8)
};

const vclp_app_desc_v1_t* reference_dynamics(unsigned generation, unsigned variant) {
    /* Each active generation has a fixed descriptor slot until retirement. */
    static vclp_app_desc_v1_t descriptors[8];
    if (generation < 1 || generation > 8 || variant > 2) return NULL;
    vclp_app_desc_v1_t* descriptor = &descriptors[generation - 1];
    *descriptor = (vclp_app_desc_v1_t){
        sizeof(*descriptor), 1, 1, {0x56, 0x43, 0x4c, 0x50, 1}, 1,
        &tasks[generation - 1][variant == 1], reference_lifecycle,
        variant == 2 ? reject_start : reference_lifecycle, reference_lifecycle, reference_lifecycle
    };
    return descriptor;
}
