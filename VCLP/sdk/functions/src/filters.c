#include "vclp/functions/filters.h"
#include <math.h>
#include <stddef.h>
#include <stdint.h>
/* All pointer arguments must designate live aligned objects. */
static int overlap(const void *a,size_t na,const void *b,size_t nb) {
    uintptr_t x=(uintptr_t)a,y=(uintptr_t)b;
    return x<=y ? y-x<na : x-y<nb;
}
static vclp_fn_status_t marker(uint32_t m) {
    return m==1 ? VCLP_FN_OK : (m==0 ? VCLP_FN_NOT_INITIALIZED : VCLP_FN_DOMAIN);
}
#define S f32
#define T float
#define MAXVAL FLT_MAX
#define GAIN_TOL 0.01
#include "filters_impl.inc"
#undef S
#undef T
#undef MAXVAL
#undef GAIN_TOL
#define S f64
#define T double
#define MAXVAL DBL_MAX
#define GAIN_TOL 1e-8
#include "filters_impl.inc"
