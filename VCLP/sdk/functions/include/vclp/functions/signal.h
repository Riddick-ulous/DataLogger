#ifndef VCLP_FUNCTIONS_SIGNAL_H
#define VCLP_FUNCTIONS_SIGNAL_H
#include "vclp/functions/types.h"
#ifdef __cplusplus
extern "C" {
#endif

/* Caller-owned, non-wire-format state. Zero-initialize before first use,
 * or call init directly. Do not edit fields after successful init. */
#define VCLP_FN_DECLARE_HYST(T, S) \
    typedef struct { T lower; T upper; uint32_t value; uint32_t initialized; } vclp_fn_hysteresis_##S##_t; \
    vclp_fn_status_t vclp_fn_hysteresis_init_##S(vclp_fn_hysteresis_##S##_t *state, T lower, T upper, uint32_t initial_value); \
    vclp_fn_status_t vclp_fn_hysteresis_reset_##S(vclp_fn_hysteresis_##S##_t *state, uint32_t initial_value); \
    vclp_fn_status_t vclp_fn_hysteresis_step_##S(vclp_fn_hysteresis_##S##_t *state, T x, uint32_t *out)
VCLP_FN_DECLARE_HYST(float, f32);
VCLP_FN_DECLARE_HYST(double, f64);
#undef VCLP_FN_DECLARE_HYST

#ifdef __cplusplus
}
#endif
#endif
