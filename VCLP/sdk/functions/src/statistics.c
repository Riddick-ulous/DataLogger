#include "vclp/functions/statistics.h"
#include "fl02_internal.h"
#include <string.h>

/* Neumaier compensation. No fast math or reassociation. */
static void accumulate(vclp_fn_accumulator_t *a, double x)
{
    double t=a->sum+x;
    a->correction += fabs(a->sum)>=fabs(x) ? (a->sum-t)+x : (x-t)+a->sum;
    a->sum=t;
}
static double total(vclp_fn_accumulator_t a) { return a.sum+a.correction; }
static int finite_acc(vclp_fn_accumulator_t a)
{
    return isfinite(a.sum) && isfinite(a.correction) && isfinite(total(a));
}
static double clamp_unit(double x) { return x<-1 ? -1 : (x>1 ? 1 : x); }
static double clamp_energy(double x) { return x<0 ? 0 : (x>1 ? 1 : x); }

/* Power-of-two scaling preserves normal binary values through rescaling.
 * Do not evaluate 2*scale when that multiplication could overflow. */
static int needs_scale(double scale, double a)
{
    return a>0 && (scale==0 || (scale<=DBL_MAX/2 && a>=2*scale));
}
static double power_scale(double a) { return scalbn(1.0,ilogb(a)); }
static void rescale(vclp_fn_accumulator_t *a, double ratio)
{
    a->sum*=ratio; a->correction*=ratio;
}

vclp_fn_status_t vclp_fn_running_init(vclp_fn_running_t *s)
{
    if (!s) return VCLP_FN_INVALID_ARGUMENT;
    vclp_fn_running_t n={0}; n.initialized=1; *s=n;
    return VCLP_FN_OK;
}
vclp_fn_status_t vclp_fn_running_reset(vclp_fn_running_t *s)
{
    if (!s) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=fl02_marker(s->initialized);
    return rc ? rc : vclp_fn_running_init(s);
}
vclp_fn_status_t vclp_fn_running_step_f64(vclp_fn_running_t *s, double x)
{
    if (!s) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=fl02_marker(s->initialized); if (rc) return rc;
    if (!isfinite(x)) return VCLP_FN_NONFINITE;
    if (s->count==VCLP_FN_MAX_SAMPLES) return VCLP_FN_OVERFLOW;
    vclp_fn_running_t n=*s;
    ++n.count;
    if (n.count==1) {
        n.origin=x; n.minimum=x; n.maximum=x;
    } else {
        double shifted=x-n.origin;
        double d=(shifted-n.mean_delta.sum)-n.mean_delta.correction;
        if (!isfinite(shifted) || !isfinite(d)) return VCLP_FN_OVERFLOW;
        double step=d/(double)n.count;
        /* Welford M2 = old M2 + d*(d-step). Store scaled energy, not
         * the potentially overflowing/underflowing unscaled product. */
        double ad=fabs(d);
        if (needs_scale(n.m2_scale,ad)) {
            double next_scale=power_scale(ad), ratio=n.m2_scale/next_scale;
            rescale(&n.m2,ratio*ratio); n.m2_scale=next_scale;
        }
        if (n.m2_scale>0) {
            double r=d/n.m2_scale;
            accumulate(&n.m2,(r*r)*((double)(n.count-1u)/n.count));
        }
        accumulate(&n.mean_delta,step);
        if (!finite_acc(n.mean_delta) || !finite_acc(n.m2)) return VCLP_FN_OVERFLOW;
        if (x<n.minimum) n.minimum=x;
        if (x>n.maximum) n.maximum=x;
    }
    double a=fabs(x);
    if (needs_scale(n.scale,a)) {
        double next_scale=power_scale(a), ratio=n.scale/next_scale;
        rescale(&n.scaled_sum,ratio); rescale(&n.squares,ratio*ratio); n.scale=next_scale;
    }
    if (n.scale>0) {
        double r=x/n.scale; accumulate(&n.scaled_sum,r); accumulate(&n.squares,r*r);
    }
    if (!finite_acc(n.scaled_sum) || !finite_acc(n.squares)) return VCLP_FN_OVERFLOW;
    *s=n; return VCLP_FN_OK;
}
vclp_fn_status_t vclp_fn_running_step_f32(vclp_fn_running_t *s, float x)
{ return vclp_fn_running_step_f64(s,(double)x); }
vclp_fn_status_t vclp_fn_running_get(const vclp_fn_running_t *s, vclp_fn_running_result_t *out)
{
    if (!s || !out || fl02_overlap(s,sizeof(*s),out,sizeof(*out))) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=fl02_marker(s->initialized); if (rc) return rc;
    if (!s->count) return VCLP_FN_DOMAIN;
    vclp_fn_running_result_t n={0};
    n.count=s->count; n.minimum=s->minimum; n.maximum=s->maximum;
    if (s->scale>0) {
        double mean=total(s->scaled_sum)/n.count;
        double lo=n.minimum/s->scale, hi=n.maximum/s->scale;
        n.mean=s->scale*(mean<lo?lo:(mean>hi?hi:mean));
        double rms=sqrt(total(s->squares)/n.count);
        double bound=fabs(lo)>fabs(hi)?fabs(lo):fabs(hi);
        n.rms=s->scale*(rms>bound?bound:rms);
    }
    n.sample_valid=n.count>1;
    if (s->m2_scale>0) {
        double m2=total(s->m2); int exponent=ilogb(s->m2_scale);
        double q=m2/n.count;
        n.variance=scalbn(q,2*exponent); n.stddev=s->m2_scale*sqrt(q);
        if (n.sample_valid) {
            q=m2/(n.count-1u);
            n.sample_variance=scalbn(q,2*exponent); n.sample_stddev=s->m2_scale*sqrt(q);
        }
    }
    if (!isfinite(n.mean) || !isfinite(n.variance) || !isfinite(n.stddev) || !isfinite(n.sample_variance) || !isfinite(n.sample_stddev) || !isfinite(n.rms)) return VCLP_FN_OVERFLOW;
    *out=n; return VCLP_FN_OK;
}

/* Bin by absolute normalized exponent, 16 exponents per bin. This limits
 * the dynamic range of squares in a bin and avoids subtracting a dominant
 * energy from a sum containing arbitrarily tiny energies. */
static unsigned moving_bin(double v)
{
    return v==0 ? VCLP_FN_MOVING_BINS : (unsigned)(ilogb(fabs(v))+511)/16u;
}
static void moving_add(vclp_fn_moving_bin_t *b, double v)
{
    ++b->count; ++b->fresh_count;
    accumulate(&b->sum,v); accumulate(&b->squares,v*v);
    accumulate(&b->fresh_sum,v); accumulate(&b->fresh_squares,v*v);
}
static void moving_remove(vclp_fn_moving_bin_t *b, double v)
{
    if (--b->count==0) {
        b->sum=(vclp_fn_accumulator_t){0}; b->squares=(vclp_fn_accumulator_t){0};
    } else {
        accumulate(&b->sum,-v); accumulate(&b->squares,-(v*v));
    }
}
static int moving_bin_finite(const vclp_fn_moving_bin_t *b)
{
    return finite_acc(b->sum) && finite_acc(b->squares) && finite_acc(b->fresh_sum) && finite_acc(b->fresh_squares);
}
static void moving_rebase(vclp_fn_moving_bin_t *bins)
{
    for (unsigned i=0;i<VCLP_FN_MOVING_BINS;++i) {
        vclp_fn_moving_bin_t *b=&bins[i];
        b->count=b->fresh_count; b->sum=b->fresh_sum; b->squares=b->fresh_squares;
        b->fresh_count=0; b->fresh_sum=(vclp_fn_accumulator_t){0}; b->fresh_squares=(vclp_fn_accumulator_t){0};
    }
}

size_t vclp_fn_minmax_workspace_count(uint32_t capacity)
{
    if (!capacity || capacity>VCLP_FN_MAX_WINDOW) return 0;
    uint32_t leaves=1; while (leaves<capacity) leaves*=2u;
    return (size_t)leaves*2u;
}
#define S f32
#define T float
#include "window_impl.inc"
#undef T
#undef S
#define S f64
#define T double
#include "window_impl.inc"
#undef T
#undef S
