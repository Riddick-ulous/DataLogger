#ifndef VCLP_FUNCTIONS_EVENTS_H
#define VCLP_FUNCTIONS_EVENTS_H
#include "vclp/functions/types.h"
#ifdef __cplusplus
extern "C" {
#endif

typedef struct { uint32_t value, rising, falling; } vclp_fn_edge_result_t;
typedef struct { uint32_t value, initialized; } vclp_fn_edge_t;
typedef struct { uint32_t value, pending, rise_samples, fall_samples, initialized; } vclp_fn_debounce_t;
vclp_fn_status_t vclp_fn_edge_init(vclp_fn_edge_t *s, uint32_t initial);
vclp_fn_status_t vclp_fn_edge_reset(vclp_fn_edge_t *s, uint32_t initial);
vclp_fn_status_t vclp_fn_edge_step(vclp_fn_edge_t *s, uint32_t input, vclp_fn_edge_result_t *out);
vclp_fn_status_t vclp_fn_debounce_init(vclp_fn_debounce_t *s, uint32_t initial, uint32_t rise_samples, uint32_t fall_samples);
vclp_fn_status_t vclp_fn_debounce_reset(vclp_fn_debounce_t *s, uint32_t initial);
vclp_fn_status_t vclp_fn_debounce_step(vclp_fn_debounce_t *s, uint32_t input, vclp_fn_edge_result_t *out);

/* Local maxima: strict rise, optional plateau, then strict fall. */
typedef struct {
    double min_height, last;
    uint32_t count, candidate_index, rising, initialized;
} vclp_fn_peak_t;
typedef struct { double value; uint32_t index, found; } vclp_fn_peak_result_t;
vclp_fn_status_t vclp_fn_peak_init(vclp_fn_peak_t *s, double min_height);
vclp_fn_status_t vclp_fn_peak_reset(vclp_fn_peak_t *s);
vclp_fn_status_t vclp_fn_peak_step_f32(vclp_fn_peak_t *s, float x, vclp_fn_peak_result_t *out);
vclp_fn_status_t vclp_fn_peak_step_f64(vclp_fn_peak_t *s, double x, vclp_fn_peak_result_t *out);
#ifdef __cplusplus
}
#endif
#endif
