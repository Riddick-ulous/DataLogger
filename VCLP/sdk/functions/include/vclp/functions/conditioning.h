#ifndef VCLP_FUNCTIONS_CONDITIONING_H
#define VCLP_FUNCTIONS_CONDITIONING_H
#include "vclp/functions/types.h"
#ifdef __cplusplus
extern "C" {
#endif
/* ICD-01 quality byte, identical bit positions. Not a new wire format. */
enum { VCLP_FN_Q_VALID=1u, VCLP_FN_Q_STALE=2u, VCLP_FN_Q_GAP=4u,
 VCLP_FN_Q_TIME_UNCERTAIN=8u, VCLP_FN_Q_SOURCE_RESET=16u,
 VCLP_FN_Q_RANGE=32u, VCLP_FN_Q_SUBSTITUTED=64u, VCLP_FN_Q_RESERVED=128u };
enum { VCLP_FN_LOOKUP_EXTRAPOLATE=2u };
#define VCLP_FN_LOOKUP_MAX_AXIS 64u
#define VCLP_FN_VOTE_MAX_SENSORS 5u
/* domain and source IDs are caller-resolved, nonzero identities. */
typedef struct {
 uint64_t source_ns;
 uint32_t source_seq, epoch, generation, domain, source_id, unit_id;
 uint8_t quality, received;
} vclp_fn_observation_meta_t;
typedef struct { uint64_t now_ns; uint32_t domain, epoch; uint8_t known; } vclp_fn_quality_clock_t;
typedef struct { uint64_t age_ns; uint8_t age_known, quality, usable; } vclp_fn_quality_view_t;
/* GAP and RANGE are optional rejection bits; mandatory rejection bits are fixed. */
vclp_fn_status_t vclp_fn_quality_assess(const vclp_fn_observation_meta_t *meta,
 const vclp_fn_quality_clock_t *clock,uint32_t unit,uint64_t max_age,uint8_t reject_mask,
 vclp_fn_quality_view_t *out);
enum { VCLP_FN_FALLBACK_REJECT=0, VCLP_FN_FALLBACK_HOLD=1,
 VCLP_FN_FALLBACK_SUBSTITUTE=2, VCLP_FN_FALLBACK_HOLD_THEN_SUBSTITUTE=3 };
enum { VCLP_FN_SELECTION_NONE=0, VCLP_FN_SELECTION_PRIMARY=1,
 VCLP_FN_SELECTION_SECONDARY=2, VCLP_FN_SELECTION_HELD=3, VCLP_FN_SELECTION_SUBSTITUTE=4 };
enum { VCLP_FN_RETURN_AUTO=0, VCLP_FN_RETURN_CONTROLLED=1 };
#define VCLP_FL07_API(T,S) \
typedef struct { T value; vclp_fn_observation_meta_t meta; } vclp_fn_observation_##S##_t; \
typedef struct { uint32_t nx,ny; const T *x,*y,*values; uint32_t px,py; } vclp_fn_lookup_##S##_t; \
typedef struct { uint32_t source[2],unit_id; uint64_t max_age_ns,hold_age_ns; uint32_t recovery_samples,policy,return_mode; uint8_t reject_mask; T substitute; } vclp_fn_fallback_config_##S##_t; \
typedef struct { vclp_fn_observation_##S##_t observation; uint8_t seen,accepted,gap; } vclp_fn_source_history_##S##_t; \
typedef struct { vclp_fn_fallback_config_##S##_t config; vclp_fn_source_history_##S##_t history[2]; vclp_fn_observation_##S##_t held; vclp_fn_quality_clock_t clock; uint32_t initialized,held_valid,active,recovery,last_kind,primary_blocked; uint8_t held_quality; } vclp_fn_fallback_##S##_t; \
typedef struct { vclp_fn_observation_##S##_t original[2],selected; vclp_fn_quality_view_t assessment[2]; uint32_t kind,previous_kind; uint8_t has_value,effective_quality,transition,source_time_known; } vclp_fn_selection_##S##_t; \
typedef struct { T trip_lo,trip_hi,recover_lo,recover_hi,max_rate,stuck_tolerance; uint64_t min_dt_ns,stuck_ns,max_age_ns; uint32_t bad_samples,good_samples,source_id,unit_id; uint8_t reject_mask; } vclp_fn_monitor_config_##S##_t; \
typedef struct { vclp_fn_monitor_config_##S##_t config; vclp_fn_source_history_##S##_t history; T anchor; uint64_t anchor_ns; vclp_fn_quality_clock_t clock; uint32_t initialized,bad,good,valid,anchor_valid; uint8_t range_bad,rate_bad,stuck; } vclp_fn_monitor_##S##_t; \
typedef struct { vclp_fn_quality_view_t assessment; uint8_t fresh,range_bad,rate_bad,stuck,valid,changed; } vclp_fn_monitor_result_##S##_t; \
typedef struct { vclp_fn_observation_##S##_t selected; uint32_t member_mask,eligible_mask,index; uint8_t has_value,effective_quality; } vclp_fn_vote_##S##_t; \
vclp_fn_status_t vclp_fn_lookup_validate_##S(const vclp_fn_lookup_##S##_t *table); \
vclp_fn_status_t vclp_fn_lookup_eval_##S(const vclp_fn_lookup_##S##_t *table,T x,T y,T *out); \
vclp_fn_status_t vclp_fn_observation_assess_##S(const vclp_fn_observation_##S##_t *sample,const vclp_fn_quality_clock_t *clock,uint32_t unit,uint64_t max_age,uint8_t reject_mask,vclp_fn_quality_view_t *out); \
vclp_fn_status_t vclp_fn_fallback_init_##S(vclp_fn_fallback_##S##_t *s,const vclp_fn_fallback_config_##S##_t *c); \
vclp_fn_status_t vclp_fn_fallback_reset_##S(vclp_fn_fallback_##S##_t *s); \
vclp_fn_status_t vclp_fn_fallback_reconfigure_##S(vclp_fn_fallback_##S##_t *s,const vclp_fn_fallback_config_##S##_t *c); \
vclp_fn_status_t vclp_fn_fallback_step_##S(vclp_fn_fallback_##S##_t *s,const vclp_fn_observation_##S##_t *primary,const vclp_fn_observation_##S##_t *secondary,const vclp_fn_quality_clock_t *clock,uint32_t allow_return,vclp_fn_selection_##S##_t *out); \
vclp_fn_status_t vclp_fn_monitor_init_##S(vclp_fn_monitor_##S##_t *s,const vclp_fn_monitor_config_##S##_t *c); \
vclp_fn_status_t vclp_fn_monitor_reset_##S(vclp_fn_monitor_##S##_t *s); \
vclp_fn_status_t vclp_fn_monitor_reconfigure_##S(vclp_fn_monitor_##S##_t *s,const vclp_fn_monitor_config_##S##_t *c); \
vclp_fn_status_t vclp_fn_monitor_step_##S(vclp_fn_monitor_##S##_t *s,const vclp_fn_observation_##S##_t *sample,const vclp_fn_quality_clock_t *clock,uint32_t allow_revalidate,vclp_fn_monitor_result_##S##_t *out); \
vclp_fn_status_t vclp_fn_disagreement_##S(const vclp_fn_observation_##S##_t *a,const vclp_fn_observation_##S##_t *b,const vclp_fn_quality_clock_t *clock,uint32_t unit,uint64_t max_age,uint64_t max_skew,uint8_t reject_mask,T tolerance,uint8_t *comparable,uint8_t *disagree); \
vclp_fn_status_t vclp_fn_vote_##S(const vclp_fn_observation_##S##_t *samples,uint32_t count,const vclp_fn_quality_clock_t *clock,uint32_t unit,uint64_t max_age,uint64_t max_skew,uint8_t reject_mask,T tolerance,vclp_fn_vote_##S##_t *out);
VCLP_FL07_API(float,f32)
VCLP_FL07_API(double,f64)
#undef VCLP_FL07_API
#ifdef __cplusplus
}
#endif
#endif
