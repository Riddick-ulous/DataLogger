#include "vclp/functions/engineering.h"
#include "vclp/functions/math.h"
#include <math.h>
#include <stddef.h>
#include <float.h>

/* Shared Binary64 kernels. No mutable globals. */
static vclp_fn_status_t eng_check(const void *out,const double *v,size_t n)
{
    if (!out) return VCLP_FN_INVALID_ARGUMENT;
    for (size_t i=0;i<n;++i) if (!isfinite(v[i])) return VCLP_FN_NONFINITE;
    return VCLP_FN_OK;
}
static int eng_finite(double a,double b) { return isfinite(a)&&isfinite(b); }
static int eng_eta(double a,double b) { return a>0.0&&a<=1.0&&b>0.0&&b<=1.0; }
static double eng_min(double a,double b) { return a<b?a:b; }
static vclp_fn_status_t eng_yaw(double v,double l,double d,double *out)
{
    if (l<=0.0||fabs(d)>=VCLP_FN_PI_F64/2.0) return VCLP_FN_DOMAIN;
    double w=(v/l)*tan(d);
    if (!isfinite(w)) return VCLP_FN_OVERFLOW;
    *out=w; return VCLP_FN_OK;
}
static int eng_integral_valid(const vclp_fn_eng_integral_t *s)
{
    return eng_finite(s->positive,s->negative)&&eng_finite(s->positive_comp,s->negative_comp)&&
           isfinite(s->previous)&&s->positive>=0.0&&s->negative>=0.0;
}
static int eng_kahan(double *sum,double *comp,double add,int nonnegative)
{
    double y=add-*comp,t=*sum+y,c=(t-*sum)-y;
    if (!eng_finite(t,c)||(nonnegative&&t<0.0)) return 0;
    *sum=t; *comp=c; return 1;
}
/* Split the linear segment exactly at zero, without |a|+|b| overflow. */
static vclp_fn_status_t eng_areas(double a,double b,double dt,double *positive,double *negative)
{
    double pos=0.0,neg=0.0;
    if ((a>=0.0&&b>=0.0)||(a<=0.0&&b<=0.0)) {
        double area=(0.5*a+0.5*b)*dt;
        if (area>=0.0) pos=area; else neg=-area;
    } else {
        double aa=fabs(a),bb=fabs(b),fa,fb;
        if (aa>=bb) { double r=bb/aa; fa=1.0/(1.0+r); fb=r/(1.0+r); }
        else { double r=aa/bb; fb=1.0/(1.0+r); fa=r/(1.0+r); }
        double left=(0.5*aa*fa)*dt,right=(0.5*bb*fb)*dt;
        pos=a>0.0?left:right; neg=a<0.0?left:right;
    }
    if (!eng_finite(pos,neg)) return VCLP_FN_OVERFLOW;
    *positive=pos; *negative=neg; return VCLP_FN_OK;
}
static vclp_fn_status_t eng_integrate(vclp_fn_eng_integral_t *s,double x,double dt)
{
    if (s->initialized!=1u) return s->initialized==0u?VCLP_FN_NOT_INITIALIZED:VCLP_FN_DOMAIN;
    if (!eng_integral_valid(s)||dt<=0.0) return VCLP_FN_DOMAIN;
    double pos,neg;
    vclp_fn_status_t st=eng_areas(s->previous,x,dt,&pos,&neg); if(st) return st;
    vclp_fn_eng_integral_t next=*s;
    if (!eng_kahan(&next.positive,&next.positive_comp,pos,1)||!eng_kahan(&next.negative,&next.negative_comp,neg,1)) return VCLP_FN_OVERFLOW;
    next.previous=x; *s=next; return VCLP_FN_OK;
}
#define T float
#define S f32
#define MAX_VALUE FLT_MAX
#include "engineering_impl.inc"
#undef T
#undef S
#undef MAX_VALUE
#define T double
#define S f64
#define MAX_VALUE DBL_MAX
#include "engineering_impl.inc"
#undef T
#undef S
#undef MAX_VALUE
