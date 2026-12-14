#include "vclp/functions/conditioning.h"
#include "vclp/functions/math.h"
#include <math.h>
#include <stddef.h>
#include <string.h>
#define MANDATORY (VCLP_FN_Q_STALE|VCLP_FN_Q_TIME_UNCERTAIN|VCLP_FN_Q_SOURCE_RESET|VCLP_FN_Q_SUBSTITUTED|VCLP_FN_Q_RESERVED)
static int overlap(const void *a,size_t na,const void *b,size_t nb) {
 uintptr_t x=(uintptr_t)a,y=(uintptr_t)b; return x<=y ? y-x<na : x-y<nb;
}
static int mask_ok(uint8_t m) { return !(m & ~(VCLP_FN_Q_GAP|VCLP_FN_Q_RANGE)); }
static int clock_ok(const vclp_fn_quality_clock_t *c) { return c&&c->known<=1&&(!c->known||c->domain!=0); }
static uint64_t diff_ns(uint64_t a,uint64_t b) { return a>b?a-b:b-a; }
static int same_source(const vclp_fn_observation_meta_t *a,const vclp_fn_observation_meta_t *b) {
 return a->domain==b->domain&&a->epoch==b->epoch&&a->generation==b->generation&&a->source_id==b->source_id&&a->unit_id==b->unit_id;
}
static uint32_t inc_to(uint32_t x,uint32_t limit) { return x<limit?x+1:x; }
static int marker(uint32_t x) { return x==1?VCLP_FN_OK:(x==0?VCLP_FN_NOT_INITIALIZED:VCLP_FN_DOMAIN); }
vclp_fn_status_t vclp_fn_quality_assess(const vclp_fn_observation_meta_t *m,const vclp_fn_quality_clock_t *c,uint32_t unit,uint64_t max_age,uint8_t reject,vclp_fn_quality_view_t *out) {
 if(!m||!c||!out||overlap(m,sizeof *m,out,sizeof *out)||overlap(c,sizeof *c,out,sizeof *out)) return VCLP_FN_INVALID_ARGUMENT;
 if(!clock_ok(c)||!unit||!mask_ok(reject)||m->received>1) return VCLP_FN_DOMAIN;
 vclp_fn_quality_view_t v={0}; v.quality=m->quality;
 if(!m->received) { v.quality &= (uint8_t)~VCLP_FN_Q_VALID; *out=v; return VCLP_FN_OK; }
 if(!c->known||!m->domain||m->domain!=c->domain||m->epoch!=c->epoch||c->now_ns<m->source_ns||(m->quality&VCLP_FN_Q_TIME_UNCERTAIN)) v.quality|=VCLP_FN_Q_TIME_UNCERTAIN;
 else { v.age_known=1; v.age_ns=c->now_ns-m->source_ns; if(v.age_ns>max_age) v.quality|=VCLP_FN_Q_STALE; }
 v.usable=(uint8_t)(m->source_id!=0&&m->unit_id==unit&&(v.quality&VCLP_FN_Q_VALID)&&!(v.quality&(MANDATORY|reject)));
 *out=v; return VCLP_FN_OK;
}
#define T float
#define S f32
#define ABS fabsf
#include "conditioning_impl.inc"
#undef T
#undef S
#undef ABS
#define T double
#define S f64
#define ABS fabs
#include "conditioning_impl.inc"
#undef T
#undef S
#undef ABS
