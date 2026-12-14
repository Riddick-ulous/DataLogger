#ifndef VCLP_FUNCTIONS_FILTERS_H
#define VCLP_FUNCTIONS_FILTERS_H
#include "vclp/functions/types.h"
#ifdef __cplusplus
extern "C" {
#endif
#define VCLP_FN_FIR_MAX_TAPS 1024u
#define VCLP_FN_SOS_MAX_SECTIONS 16u
#define VCLP_FN_BUTTERWORTH_MAX_ORDER 16u
/* All configuration and state objects are caller-owned; see FL03.md. */
enum { VCLP_FN_INTEGRATE_FORWARD=0, VCLP_FN_INTEGRATE_BACKWARD=1, VCLP_FN_INTEGRATE_TRAPEZOID=2 };
enum { VCLP_FN_FILTER_LOWPASS=0, VCLP_FN_FILTER_HIGHPASS=1, VCLP_FN_FILTER_NOTCH=2 };
#define VCLP_FL03_DECLARE(T,S) \
 typedef struct { T alpha,y; uint32_t initialized; } vclp_fn_smooth_##S##_t; \
 typedef struct { T pole,x,y; uint32_t initialized; } vclp_fn_highpass_##S##_t; \
 typedef struct { T up,down,y; uint32_t initialized; } vclp_fn_rate_##S##_t; \
 typedef struct { T dt,sum,correction,previous; uint32_t method,initialized; } vclp_fn_integrator_##S##_t; \
 typedef struct { T inv_dt,alpha,previous,y; uint32_t initialized; } vclp_fn_diff_##S##_t; \
 typedef struct { T alpha,gain,y; uint32_t initialized; } vclp_fn_leaky_##S##_t; \
 typedef struct { T b0,b1,b2,a1,a2; } vclp_fn_sos_coeff_##S##_t; \
 typedef struct { vclp_fn_sos_coeff_##S##_t c; T z1,z2; uint32_t initialized; } vclp_fn_biquad_##S##_t; \
 typedef struct { vclp_fn_biquad_##S##_t section[VCLP_FN_SOS_MAX_SECTIONS]; uint32_t count,initialized; } vclp_fn_cascade_##S##_t; \
 typedef struct { T *workspace; uint32_t count,head,initialized; } vclp_fn_fir_##S##_t; \
 vclp_fn_status_t vclp_fn_pt1_alpha_##S(T tau,T dt,T *out); \
 vclp_fn_status_t vclp_fn_highpass_pole_##S(T tau,T dt,T *out); \
 vclp_fn_status_t vclp_fn_smooth_init_##S(vclp_fn_smooth_##S##_t *s,T alpha,T initial); \
 vclp_fn_status_t vclp_fn_smooth_reconfigure_##S(vclp_fn_smooth_##S##_t *s,T alpha); \
 vclp_fn_status_t vclp_fn_smooth_reset_##S(vclp_fn_smooth_##S##_t *s,T initial); \
 vclp_fn_status_t vclp_fn_smooth_step_##S(vclp_fn_smooth_##S##_t *s,T x,T *out); \
 vclp_fn_status_t vclp_fn_complementary_step_##S(vclp_fn_smooth_##S##_t *s,T prediction,T measurement,T *out); \
 vclp_fn_status_t vclp_fn_highpass_init_##S(vclp_fn_highpass_##S##_t *s,T pole,T previous,T initial); \
 vclp_fn_status_t vclp_fn_highpass_reconfigure_##S(vclp_fn_highpass_##S##_t *s,T pole); \
 vclp_fn_status_t vclp_fn_highpass_reset_##S(vclp_fn_highpass_##S##_t *s,T previous,T initial); \
 vclp_fn_status_t vclp_fn_highpass_step_##S(vclp_fn_highpass_##S##_t *s,T x,T *out); \
 vclp_fn_status_t vclp_fn_rate_init_##S(vclp_fn_rate_##S##_t *s,T up,T down,T dt,T initial); \
 vclp_fn_status_t vclp_fn_rate_reconfigure_##S(vclp_fn_rate_##S##_t *s,T up,T down,T dt); \
 vclp_fn_status_t vclp_fn_rate_reset_##S(vclp_fn_rate_##S##_t *s,T initial); \
 vclp_fn_status_t vclp_fn_rate_step_##S(vclp_fn_rate_##S##_t *s,T x,T *out); \
 vclp_fn_status_t vclp_fn_integrator_init_##S(vclp_fn_integrator_##S##_t *s,T dt,uint32_t method,T initial,T previous); \
 vclp_fn_status_t vclp_fn_integrator_reconfigure_##S(vclp_fn_integrator_##S##_t *s,T dt,uint32_t method); \
 vclp_fn_status_t vclp_fn_integrator_reset_##S(vclp_fn_integrator_##S##_t *s,T initial,T previous); \
 vclp_fn_status_t vclp_fn_integrator_step_##S(vclp_fn_integrator_##S##_t *s,T x,T *out); \
 vclp_fn_status_t vclp_fn_diff_init_##S(vclp_fn_diff_##S##_t *s,T dt,T alpha,T previous,T initial); \
 vclp_fn_status_t vclp_fn_diff_reconfigure_##S(vclp_fn_diff_##S##_t *s,T dt,T alpha); \
 vclp_fn_status_t vclp_fn_diff_reset_##S(vclp_fn_diff_##S##_t *s,T previous,T initial); \
 vclp_fn_status_t vclp_fn_diff_step_##S(vclp_fn_diff_##S##_t *s,T x,T *out); \
 vclp_fn_status_t vclp_fn_leaky_init_##S(vclp_fn_leaky_##S##_t *s,T tau,T dt,T initial); \
 vclp_fn_status_t vclp_fn_leaky_reconfigure_##S(vclp_fn_leaky_##S##_t *s,T tau,T dt); \
 vclp_fn_status_t vclp_fn_leaky_reset_##S(vclp_fn_leaky_##S##_t *s,T initial); \
 vclp_fn_status_t vclp_fn_leaky_step_##S(vclp_fn_leaky_##S##_t *s,T x,T *out); \
 vclp_fn_status_t vclp_fn_sos_validate_##S(const vclp_fn_sos_coeff_##S##_t *c); \
 vclp_fn_status_t vclp_fn_sos_design_##S(uint32_t kind,T fs,T fc,T q,vclp_fn_sos_coeff_##S##_t *out); \
 vclp_fn_status_t vclp_fn_pt2_design_##S(T fs,T fn,T damping,vclp_fn_sos_coeff_##S##_t *out); \
 vclp_fn_status_t vclp_fn_butterworth_##S(uint32_t kind,T fs,T fc,uint32_t order,vclp_fn_sos_coeff_##S##_t *out,uint32_t capacity); \
 vclp_fn_status_t vclp_fn_biquad_init_##S(vclp_fn_biquad_##S##_t *s,const vclp_fn_sos_coeff_##S##_t *c,T z1,T z2); \
 vclp_fn_status_t vclp_fn_biquad_reconfigure_##S(vclp_fn_biquad_##S##_t *s,const vclp_fn_sos_coeff_##S##_t *c); \
 vclp_fn_status_t vclp_fn_biquad_reset_##S(vclp_fn_biquad_##S##_t *s,T z1,T z2); \
 vclp_fn_status_t vclp_fn_biquad_step_##S(vclp_fn_biquad_##S##_t *s,T x,T *out); \
 vclp_fn_status_t vclp_fn_cascade_init_##S(vclp_fn_cascade_##S##_t *s,const vclp_fn_sos_coeff_##S##_t *c,uint32_t count); \
 vclp_fn_status_t vclp_fn_cascade_reconfigure_##S(vclp_fn_cascade_##S##_t *s,const vclp_fn_sos_coeff_##S##_t *c,uint32_t count); \
 vclp_fn_status_t vclp_fn_cascade_reset_##S(vclp_fn_cascade_##S##_t *s); \
 vclp_fn_status_t vclp_fn_cascade_step_##S(vclp_fn_cascade_##S##_t *s,T x,T *out); \
 vclp_fn_status_t vclp_fn_fir_init_##S(vclp_fn_fir_##S##_t *s,const T *c,uint32_t count,T *workspace,uint32_t capacity,T initial); \
 vclp_fn_status_t vclp_fn_fir_reconfigure_##S(vclp_fn_fir_##S##_t *s,const T *c,uint32_t count); \
 vclp_fn_status_t vclp_fn_fir_reset_##S(vclp_fn_fir_##S##_t *s,T initial); \
 vclp_fn_status_t vclp_fn_fir_step_##S(vclp_fn_fir_##S##_t *s,T x,T *out)
VCLP_FL03_DECLARE(float,f32);
VCLP_FL03_DECLARE(double,f64);
#undef VCLP_FL03_DECLARE
#ifdef __cplusplus
}
#endif
#endif
