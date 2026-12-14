#include "vclp/functions/events.h"
#include "fl02_internal.h"

static vclp_fn_edge_result_t edge_result(uint32_t old, uint32_t next)
{
    vclp_fn_edge_result_t r={next,old==0 && next==1,old==1 && next==0}; return r;
}
vclp_fn_status_t vclp_fn_edge_init(vclp_fn_edge_t *s, uint32_t initial)
{
    if (!s) return VCLP_FN_INVALID_ARGUMENT;
    if (initial>1) return VCLP_FN_DOMAIN;
    vclp_fn_edge_t n={initial,1}; *s=n; return VCLP_FN_OK;
}
vclp_fn_status_t vclp_fn_edge_reset(vclp_fn_edge_t *s, uint32_t initial)
{
    if (!s) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=fl02_marker(s->initialized); if (rc) return rc;
    if (s->value>1) return VCLP_FN_DOMAIN;
    return vclp_fn_edge_init(s,initial);
}
vclp_fn_status_t vclp_fn_edge_step(vclp_fn_edge_t *s, uint32_t input, vclp_fn_edge_result_t *out)
{
    if (!s || !out || fl02_overlap(s,sizeof(*s),out,sizeof(*out))) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=fl02_marker(s->initialized); if (rc) return rc;
    if (s->value>1 || input>1) return VCLP_FN_DOMAIN;
    *out=edge_result(s->value,input); s->value=input; return VCLP_FN_OK;
}
vclp_fn_status_t vclp_fn_debounce_init(vclp_fn_debounce_t *s, uint32_t initial, uint32_t rise_samples, uint32_t fall_samples)
{
    if (!s) return VCLP_FN_INVALID_ARGUMENT;
    if (initial>1 || !rise_samples || !fall_samples) return VCLP_FN_DOMAIN;
    vclp_fn_debounce_t n={initial,0,rise_samples,fall_samples,1}; *s=n; return VCLP_FN_OK;
}
static int32_t debounce_valid(const vclp_fn_debounce_t *s)
{
    if (!s) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=fl02_marker(s->initialized); if (rc) return rc;
    if (s->value>1 || !s->rise_samples || !s->fall_samples || s->pending>=(s->value?s->fall_samples:s->rise_samples)) return VCLP_FN_DOMAIN;
    return VCLP_FN_OK;
}
vclp_fn_status_t vclp_fn_debounce_reset(vclp_fn_debounce_t *s, uint32_t initial)
{
    int32_t rc=debounce_valid(s); if (rc) return rc;
    return vclp_fn_debounce_init(s,initial,s->rise_samples,s->fall_samples);
}
vclp_fn_status_t vclp_fn_debounce_step(vclp_fn_debounce_t *s, uint32_t input, vclp_fn_edge_result_t *out)
{
    if (!s || !out || fl02_overlap(s,sizeof(*s),out,sizeof(*out))) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=debounce_valid(s); if (rc) return rc;
    if (input>1) return VCLP_FN_DOMAIN;
    uint32_t old=s->value;
    if (input==old) s->pending=0;
    else if (++s->pending==(input?s->rise_samples:s->fall_samples)) { s->value=input; s->pending=0; }
    *out=edge_result(old,s->value); return VCLP_FN_OK;
}
vclp_fn_status_t vclp_fn_peak_init(vclp_fn_peak_t *s, double min_height)
{
    if (!s) return VCLP_FN_INVALID_ARGUMENT;
    if (!isfinite(min_height)) return VCLP_FN_NONFINITE;
    vclp_fn_peak_t n={0}; n.min_height=min_height; n.initialized=1; *s=n;
    return VCLP_FN_OK;
}
vclp_fn_status_t vclp_fn_peak_reset(vclp_fn_peak_t *s)
{
    if (!s) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=fl02_marker(s->initialized); if (rc) return rc;
    return vclp_fn_peak_init(s,s->min_height);
}
vclp_fn_status_t vclp_fn_peak_step_f64(vclp_fn_peak_t *s, double x, vclp_fn_peak_result_t *out)
{
    if (!s || !out || fl02_overlap(s,sizeof(*s),out,sizeof(*out))) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=fl02_marker(s->initialized); if (rc) return rc;
    if (!isfinite(x)) return VCLP_FN_NONFINITE;
    if (s->count==UINT32_MAX) return VCLP_FN_OVERFLOW;
    vclp_fn_peak_result_t event={0};
    if (s->count) {
        if (x>s->last) { s->rising=1; s->candidate_index=s->count; }
        else if (x<s->last) {
            if (s->rising && s->last>=s->min_height) { event.found=1; event.value=s->last; event.index=s->candidate_index; }
            s->rising=0;
        }
    }
    s->last=x; ++s->count; *out=event; return VCLP_FN_OK;
}
vclp_fn_status_t vclp_fn_peak_step_f32(vclp_fn_peak_t *s, float x, vclp_fn_peak_result_t *out)
{ return vclp_fn_peak_step_f64(s,(double)x,out); }
