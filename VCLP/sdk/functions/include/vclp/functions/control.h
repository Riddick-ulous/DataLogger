#ifndef VCLP_FUNCTIONS_CONTROL_H
#define VCLP_FUNCTIONS_CONTROL_H
#include "vclp/functions/types.h"
#ifdef __cplusplus
extern "C" {
#endif
/* Integration method numbers match FL03. See FL04.md for sample timing. */
enum { VCLP_FN_CONTROL_FORWARD=0, VCLP_FN_CONTROL_BACKWARD=1, VCLP_FN_CONTROL_TRAPEZOID=2 };
enum { VCLP_FN_AW_NONE=0, VCLP_FN_AW_CONDITIONAL=1, VCLP_FN_AW_BACK_CALCULATION=2 };
enum { VCLP_FN_CONTROL_AUTO=0, VCLP_FN_CONTROL_MANUAL=1 };
enum { VCLP_FN_CONTROL_PRESERVE=0, VCLP_FN_CONTROL_TRACK_NEXT=1 };
#define VCLP_FL04_DECLARE(T,S) \
 typedef struct { T kp,ki,kd,dt,derivative_tau,beta,gamma,kaw,u_min,u_max,i_min,i_max; uint32_t method,anti_windup; } vclp_fn_pid_config_##S##_t; \
 typedef struct { vclp_fn_pid_config_##S##_t c; T ki_dt,inv_dt,alpha,aw_dt; uint32_t initialized; } vclp_fn_pid_prepared_##S##_t; \
 typedef struct { T setpoint,measurement,feedforward,manual,realized_previous; uint64_t realized_sequence; uint32_t mode,external_valid; } vclp_fn_pid_input_##S##_t; \
 typedef struct { T p,i,d,feedforward,model,raw,limited,tracking_target; uint64_t sequence; uint32_t tracking,matched; } vclp_fn_pid_output_##S##_t; \
 typedef struct { vclp_fn_pid_prepared_##S##_t config; T integral,correction,rate,previous_r,previous_y,last_raw,last_limited; uint64_t next_sequence; uint32_t last_mode,pending_track,initialized; } vclp_fn_pid_##S##_t; \
 vclp_fn_status_t vclp_fn_pid_prepare_##S(const vclp_fn_pid_config_##S##_t *c,vclp_fn_pid_prepared_##S##_t *out); \
 vclp_fn_status_t vclp_fn_pid_init_##S(vclp_fn_pid_##S##_t *s,const vclp_fn_pid_prepared_##S##_t *c,T r,T y,T integral,T rate); \
 vclp_fn_status_t vclp_fn_pid_reset_##S(vclp_fn_pid_##S##_t *s,T r,T y,T integral,T rate); \
 vclp_fn_status_t vclp_fn_pid_reconfigure_##S(vclp_fn_pid_##S##_t *s,const vclp_fn_pid_prepared_##S##_t *c,uint32_t policy); \
 vclp_fn_status_t vclp_fn_pid_step_##S(vclp_fn_pid_##S##_t *s,const vclp_fn_pid_input_##S##_t *in,vclp_fn_pid_output_##S##_t *out)
VCLP_FL04_DECLARE(float,f32);
VCLP_FL04_DECLARE(double,f64);
#undef VCLP_FL04_DECLARE
#ifdef __cplusplus
}
#endif
#endif
