#ifndef VCLP_FUNCTIONS_STATISTICS_H
#define VCLP_FUNCTIONS_STATISTICS_H
#include "vclp/functions/types.h"
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif

#define VCLP_FN_MAX_WINDOW UINT32_C(65536)
#define VCLP_FN_MAX_SAMPLES UINT32_MAX
#define VCLP_FN_MOVING_BINS 32u

/* All accumulators/results are binary64, including for binary32 input. */
typedef struct { double sum, correction; } vclp_fn_accumulator_t;
typedef struct {
    vclp_fn_accumulator_t mean_delta, m2, scaled_sum, squares;
    double origin, scale, m2_scale, minimum, maximum;
    uint32_t count, initialized;
} vclp_fn_running_t;
typedef struct {
    double mean, variance, stddev, sample_variance, sample_stddev, rms, minimum, maximum;
    uint32_t count, sample_valid;
} vclp_fn_running_result_t;
vclp_fn_status_t vclp_fn_running_init(vclp_fn_running_t *s);
vclp_fn_status_t vclp_fn_running_reset(vclp_fn_running_t *s);
vclp_fn_status_t vclp_fn_running_step_f32(vclp_fn_running_t *s, float x);
vclp_fn_status_t vclp_fn_running_step_f64(vclp_fn_running_t *s, double x);
vclp_fn_status_t vclp_fn_running_get(const vclp_fn_running_t *s, vclp_fn_running_result_t *out);

typedef struct {
    vclp_fn_accumulator_t sum, squares, fresh_sum, fresh_squares;
    uint32_t count, fresh_count;
} vclp_fn_moving_bin_t;
typedef struct { double mean, rms; uint32_t count; } vclp_fn_moving_result_t;
typedef struct { double minimum, maximum; uint32_t count; } vclp_fn_minmax_result_t;
/* Tree workspace in nodes; zero for inadmissible capacity. */
size_t vclp_fn_minmax_workspace_count(uint32_t capacity);

#define VCLP_FN_DECLARE_WINDOW(T,S) \
    typedef struct { \
        T *buffer; double max_abs; \
        vclp_fn_moving_bin_t bins[VCLP_FN_MOVING_BINS]; \
        uint32_t capacity, count, head, initialized; \
    } vclp_fn_moving_##S##_t; \
    typedef struct { T minimum, maximum; } vclp_fn_minmax_node_##S##_t; \
    typedef struct { \
        vclp_fn_minmax_node_##S##_t *tree; \
        uint32_t capacity, leaves, count, head, initialized; \
    } vclp_fn_minmax_##S##_t; \
    vclp_fn_status_t vclp_fn_moving_init_##S(vclp_fn_moving_##S##_t *s, T *buffer, size_t buffer_count, uint32_t capacity, double max_abs); \
    vclp_fn_status_t vclp_fn_moving_reset_##S(vclp_fn_moving_##S##_t *s); \
    vclp_fn_status_t vclp_fn_moving_step_##S(vclp_fn_moving_##S##_t *s, T x); \
    vclp_fn_status_t vclp_fn_moving_get_##S(const vclp_fn_moving_##S##_t *s, vclp_fn_moving_result_t *out); \
    vclp_fn_status_t vclp_fn_minmax_init_##S(vclp_fn_minmax_##S##_t *s, vclp_fn_minmax_node_##S##_t *tree, size_t node_count, uint32_t capacity); \
    vclp_fn_status_t vclp_fn_minmax_reset_##S(vclp_fn_minmax_##S##_t *s); \
    vclp_fn_status_t vclp_fn_minmax_step_##S(vclp_fn_minmax_##S##_t *s, T x); \
    vclp_fn_status_t vclp_fn_minmax_get_##S(const vclp_fn_minmax_##S##_t *s, vclp_fn_minmax_result_t *out)
VCLP_FN_DECLARE_WINDOW(float,f32);
VCLP_FN_DECLARE_WINDOW(double,f64);
#undef VCLP_FN_DECLARE_WINDOW
#ifdef __cplusplus
}
#endif
#endif
