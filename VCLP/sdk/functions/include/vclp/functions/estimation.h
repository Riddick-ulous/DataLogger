#ifndef VCLP_FUNCTIONS_ESTIMATION_H
#define VCLP_FUNCTIONS_ESTIMATION_H
#include "vclp/functions/types.h"
#ifdef __cplusplus
extern "C" {
#endif
#define VCLP_FN_KF_MAX_N 8u
#define VCLP_FN_KF_MAX_M 4u
/* Disposable computation scratch, shared across profiles. Never persistent. */
typedef struct { double a[64],noise[64],p[64],tmp[64],next[64],kh[64];
    double x[8],y[8],v[4],hx[4],ph[32],sv[16],l[16],g[32],sol[4];
} vclp_fn_kf_scratch_t;
/* Positive non-error outcomes and additional numerical errors, FL05 only. */
enum { VCLP_FN_EST_GATED=1, VCLP_FN_EST_MISSING=2, VCLP_FN_EST_SINGULAR=-6, VCLP_FN_EST_COVARIANCE=-7 };
#define VCLP_EST_API(T,S) \
typedef struct { uint64_t epoch; uint32_t n, initialized; T x[8], p[64]; } vclp_fn_kf_##S##_t; \
typedef struct { uint64_t epoch; uint32_t n,m; T innovation[4], covariance[16], gain[32], nis; } vclp_fn_kf_workspace_##S##_t; \
typedef struct { uint64_t epoch; uint32_t initialized; T position,velocity,alpha,beta,dt; } vclp_fn_ab_##S##_t; \
vclp_fn_status_t vclp_fn_mat_mul_##S(uint32_t r,uint32_t k,uint32_t c,const T *a,const T *b,T *out); \
vclp_fn_status_t vclp_fn_mat_transpose_##S(uint32_t r,uint32_t c,const T *a,T *out); \
vclp_fn_status_t vclp_fn_mat_add_##S(uint32_t r,uint32_t c,const T *a,const T *b,T *out); \
vclp_fn_status_t vclp_fn_mat_gram_##S(uint32_t r,uint32_t c,const T *a,T *out); \
vclp_fn_status_t vclp_fn_vec_dot_##S(uint32_t n,const T *a,const T *b,T *out); \
vclp_fn_status_t vclp_fn_vec_norm_##S(uint32_t n,const T *a,T *out); \
vclp_fn_status_t vclp_fn_cov_validate_##S(uint32_t n,const T *p); \
vclp_fn_status_t vclp_fn_cholesky_##S(uint32_t n,const T *a,T *lower); \
vclp_fn_status_t vclp_fn_tri_solve_##S(uint32_t n,uint32_t transpose,const T *lower,const T *b,T *out); \
vclp_fn_status_t vclp_fn_cv_model_##S(T dt,T acceleration_psd,T *f,T *q); \
vclp_fn_status_t vclp_fn_kf_init_##S(vclp_fn_kf_##S##_t *s,uint32_t n,uint64_t epoch,const T *x,const T *p); \
vclp_fn_status_t vclp_fn_kf_predict_##S(vclp_fn_kf_##S##_t *s,uint64_t epoch,const T *f,const T *q,const T *model,vclp_fn_kf_scratch_t *scratch); \
vclp_fn_status_t vclp_fn_kf_correct_##S(vclp_fn_kf_##S##_t *s,uint64_t epoch,uint32_t m,const T *h,const T *r,const T *z,const T *model,T gate,vclp_fn_kf_workspace_##S##_t *w,vclp_fn_kf_scratch_t *scratch); \
vclp_fn_status_t vclp_fn_ab_init_##S(vclp_fn_ab_##S##_t *s,uint64_t epoch,T position,T velocity,T alpha,T beta); \
vclp_fn_status_t vclp_fn_ab_predict_##S(vclp_fn_ab_##S##_t *s,uint64_t epoch,T dt); \
vclp_fn_status_t vclp_fn_ab_correct_##S(vclp_fn_ab_##S##_t *s,uint64_t epoch,T measurement); \
vclp_fn_status_t vclp_fn_quat_normalize_##S(const T *q,T *out); \
vclp_fn_status_t vclp_fn_quat_mul_##S(const T *a,const T *b,T *out); \
vclp_fn_status_t vclp_fn_quat_rotate_##S(const T *q,const T *v,uint32_t inverse,T *out); \
vclp_fn_status_t vclp_fn_imu_complementary_##S(const T *q,const T *gyro,const T *accel,T dt,T weight,T *out);
VCLP_EST_API(float,f32)
VCLP_EST_API(double,f64)
#undef VCLP_EST_API
#ifdef __cplusplus
}
#endif
#endif
