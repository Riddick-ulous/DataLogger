#include "vclp/functions/estimation.h"
#include <math.h>
#include <stddef.h>
#include <string.h>
/* All matrix kernels use binary64, even with binary32 external storage. */
#define N VCLP_FN_KF_MAX_N
#define M VCLP_FN_KF_MAX_M
#define OK VCLP_FN_OK
#define BAD VCLP_FN_INVALID_ARGUMENT
#define DOM VCLP_FN_DOMAIN
#define NF VCLP_FN_NONFINITE
#define OV VCLP_FN_OVERFLOW
#define NI VCLP_FN_NOT_INITIALIZED
#define TRY(e) do { vclp_fn_status_t rc_=(e); if(rc_!=OK)return rc_; } while(0)
static int overlap(const void *a,size_t na,const void *b,size_t nb) {
    uintptr_t x=(uintptr_t)a,y=(uintptr_t)b; return x<=y?y-x<na:x-y<nb;
}
static int dim(uint32_t n) { return n>=1 && n<=N; }
static int finite_array(const double *a,unsigned n) {
    for(unsigned i=0;i<n;++i)if(!isfinite(a[i]))return 0;
    return 1;
}
static void mm(unsigned r,unsigned k,unsigned c,const double *a,const double *b,double *o) {
    for(unsigned i=0;i<r;++i)for(unsigned j=0;j<c;++j){double v=0;for(unsigned l=0;l<k;++l)v+=a[i*k+l]*b[l*c+j];o[i*c+j]=v;}
}
/* A B^T, compute one triangle and mirror when symmetric is requested. */
static void mmt(unsigned r,unsigned k,unsigned c,const double *a,const double *b,double *o,int sym) {
    for(unsigned i=0;i<r;++i)for(unsigned j=0;j<(sym?i+1:c);++j){double v=0;for(unsigned l=0;l<k;++l)v+=a[i*k+l]*b[j*k+l];o[i*c+j]=v;if(sym)o[j*c+i]=v;}
}
/* PSD admission on the correlation-scaled matrix. Exact symmetry is required.
 * Complete diagonal pivoting; zero/near-zero residual block checked explicitly.
 * No matrix modification outside this local validation copy. */
static vclp_fn_status_t psd(unsigned n,const double *p,double tol) {
    double a[64]={0},d[8];
    if(!finite_array(p,n*n))return NF;
    for(unsigned i=0;i<n;++i){if(p[i*n+i]<0)return DOM;d[i]=sqrt(p[i*n+i]);}
    for(unsigned i=0;i<n;++i)for(unsigned j=0;j<n;++j){
        if(p[i*n+j]!=p[j*n+i])return DOM;
        if(d[i]==0 || d[j]==0){if(p[i*n+j]!=0)return DOM;continue;}
        /* Divide by larger sqrt first, avoiding unnecessary intermediate overflow. */
        double hi=d[i]>d[j]?d[i]:d[j],lo=d[i]>d[j]?d[j]:d[i];
        double v=(p[i*n+j]/hi)/lo;
        if(!isfinite(v)||fabs(v)>1+tol)return DOM;
        a[i*n+j]=i==j?1:v;
    }
    for(unsigned k=0;k<n;++k){
        unsigned pivot=k;for(unsigned i=k+1;i<n;++i)if(a[i*n+i]>a[pivot*n+pivot])pivot=i;
        if(pivot!=k){for(unsigned j=0;j<n;++j){double t=a[k*n+j];a[k*n+j]=a[pivot*n+j];a[pivot*n+j]=t;}for(unsigned i=0;i<n;++i){double t=a[i*n+k];a[i*n+k]=a[i*n+pivot];a[i*n+pivot]=t;}}
        double d0=a[k*n+k];
        if(d0<=tol){for(unsigned i=k;i<n;++i)for(unsigned j=k;j<n;++j)if(fabs(a[i*n+j])>tol)return DOM;return OK;}
        for(unsigned i=k+1;i<n;++i)for(unsigned j=k+1;j<=i;++j){double v=a[i*n+j]-(a[i*n+k]/d0)*a[j*n+k];if(!isfinite(v))return OV;a[i*n+j]=a[j*n+i]=v;}
    }
    return OK;
}
/* Strict SPD solve admission: scaled pivot threshold relative to maximum diagonal.
 * This is a conservative pivot criterion, not a condition-number estimator. */
static vclp_fn_status_t chol(unsigned n,const double *a,double *l,double tol) {
    double scale=0;
    if(!finite_array(a,n*n))return NF;
    for(unsigned i=0;i<n;++i){if(a[i*n+i]>scale)scale=a[i*n+i];for(unsigned j=0;j<i;++j)if(a[i*n+j]!=a[j*n+i])return DOM;}
    if(scale<=0)return DOM;
    for(unsigned i=0;i<n*n;++i)l[i]=0;
    for(unsigned i=0;i<n;++i)for(unsigned j=0;j<=i;++j){double v=a[i*n+j];for(unsigned k=0;k<j;++k)v-=l[i*n+k]*l[j*n+k];
        if(!isfinite(v))return OV;
        if(i==j){if(v<=0 || v/scale<=tol)return DOM;l[i*n+j]=sqrt(v);}else l[i*n+j]=v/l[j*n+j];
        if(!isfinite(l[i*n+j]))return OV;
    }
    return OK;
}
static vclp_fn_status_t tri(unsigned n,unsigned trans,const double *l,const double *b,double *x) {
    for(unsigned k=0;k<n;++k){unsigned i=trans?n-1-k:k;double v=b[i];for(unsigned j=0;j<k;++j){unsigned h=trans?n-1-j:j;v-=(trans?l[h*n+i]:l[i*n+h])*x[h];}
        if(l[i*n+i]==0)return DOM;
        x[i]=v/l[i*n+i];if(!isfinite(x[i]))return OV;
    }return OK;
}
static vclp_fn_status_t solve(unsigned n,const double *l,const double *b,double *x) {double y[8];TRY(tri(n,0,l,b,y));return tri(n,1,l,y,x);}
static vclp_fn_status_t norm(double *a,unsigned n) {
    double scale=0,sum=0;for(unsigned i=0;i<n;++i){if(!isfinite(a[i]))return NF;if(fabs(a[i])>scale)scale=fabs(a[i]);}
    if(scale==0)return DOM;
    for(unsigned i=0;i<n;++i){a[i]/=scale;sum+=a[i]*a[i];}sum=sqrt(sum);
    for(unsigned i=0;i<n;++i)a[i]/=sum;
    return OK;
}
static void cross(const double *a,const double *b,double *o){o[0]=a[1]*b[2]-a[2]*b[1];o[1]=a[2]*b[0]-a[0]*b[2];o[2]=a[0]*b[1]-a[1]*b[0];}
static void qmul(const double *a,const double *b,double *o){
    o[0]=a[0]*b[0]-a[1]*b[1]-a[2]*b[2]-a[3]*b[3];
    o[1]=a[0]*b[1]+a[1]*b[0]+a[2]*b[3]-a[3]*b[2];
    o[2]=a[0]*b[2]-a[1]*b[3]+a[2]*b[0]+a[3]*b[1];
    o[3]=a[0]*b[3]+a[1]*b[2]-a[2]*b[1]+a[3]*b[0];
}
static void rotate(const double *q,const double *v,unsigned inverse,double *o){
    double u[3],t[3],b[3];for(unsigned i=0;i<3;++i)u[i]=inverse?-q[i+1]:q[i+1];
    cross(u,v,t);for(unsigned i=0;i<3;++i)t[i]*=2;cross(u,t,b);
    for(unsigned i=0;i<3;++i)o[i]=v[i]+q[0]*t[i]+b[i];
}
#define T float
#define S f32
#define EPS FLT_EPSILON
#define MAXVAL FLT_MAX
#include "estimation_impl.inc"
#undef T
#undef S
#undef EPS
#undef MAXVAL
#define T double
#define S f64
#define EPS DBL_EPSILON
#define MAXVAL DBL_MAX
#include "estimation_impl.inc"
#undef T
#undef S
#undef EPS
#undef MAXVAL
