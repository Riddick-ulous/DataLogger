#ifndef VCLP_FUNCTIONS_MATH_H
#define VCLP_FUNCTIONS_MATH_H
#include "vclp/functions/types.h"
#ifdef __cplusplus
extern "C" {
#endif

/* All numeric inputs must be finite. On failure a valid output is unchanged.
 * See README.md for ranges, error precedence and floating-point contract. */
#define VCLP_FN_DECLARE_MATH(T, S) \
    vclp_fn_status_t vclp_fn_clamp_##S(T x, T lo, T hi, T *out); \
    vclp_fn_status_t vclp_fn_lerp_##S(T a, T b, T t, T *out); \
    vclp_fn_status_t vclp_fn_bilerp_##S(T z00, T z10, T z01, T z11, T tx, T ty, T *out); \
    vclp_fn_status_t vclp_fn_normalize_##S(T x, T lo, T hi, vclp_fn_range_policy_t policy, T *out); \
    vclp_fn_status_t vclp_fn_map_##S(T x, T in_lo, T in_hi, T out_lo, T out_hi, vclp_fn_range_policy_t policy, T *out); \
    vclp_fn_status_t vclp_fn_deadband_##S(T x, T half_width, T *out); \
    vclp_fn_status_t vclp_fn_safe_div_##S(T numerator, T denominator, T min_abs_denominator, T *out); \
    vclp_fn_status_t vclp_fn_wrap_rad_##S(T angle, T *out); \
    vclp_fn_status_t vclp_fn_wrap_deg_##S(T angle, T *out); \
    vclp_fn_status_t vclp_fn_gain_offset_##S(T x, T gain, T offset, T *out)
VCLP_FN_DECLARE_MATH(float, f32);
VCLP_FN_DECLARE_MATH(double, f64);
#undef VCLP_FN_DECLARE_MATH

#define VCLP_FN_PI_F32 3.14159265358979323846264338327950288f
#define VCLP_FN_PI_F64 3.14159265358979323846264338327950288

#ifdef __cplusplus
}
#endif
#endif
