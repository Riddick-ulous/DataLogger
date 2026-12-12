#include "vclp/functions/functions.h"
#include <stdio.h>
#include <string.h>
#include <math.h>
#include "golden_vectors.h"
#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define RUN(T,S,V) \
static int CAT(run_,S)(void) { \
  size_t count = sizeof(V)/sizeof(V[0]); \
  for (size_t i=0;i<count;++i) { \
    const T *a=V[i].a; T out=(T)-999; vclp_fn_status_t rc=VCLP_FN_INVALID_ARGUMENT; \
    switch(V[i].op) { \
    case OP_CLAMP: rc=CAT(vclp_fn_clamp_,S)(a[0],a[1],a[2],&out); break; \
    case OP_LERP: rc=CAT(vclp_fn_lerp_,S)(a[0],a[1],a[2],&out); break; \
    case OP_BILERP: rc=CAT(vclp_fn_bilerp_,S)(a[0],a[1],a[2],a[3],a[4],a[5],&out); break; \
    case OP_NORMALIZE: rc=CAT(vclp_fn_normalize_,S)(a[0],a[1],a[2],VCLP_FN_CLAMP,&out); break; \
    case OP_MAP: rc=CAT(vclp_fn_map_,S)(a[0],a[1],a[2],a[3],a[4],VCLP_FN_CLAMP,&out); break; \
    case OP_DEADBAND: rc=CAT(vclp_fn_deadband_,S)(a[0],a[1],&out); break; \
    case OP_DIV: rc=CAT(vclp_fn_safe_div_,S)(a[0],a[1],a[2],&out); break; \
    case OP_WRAP_RAD: rc=CAT(vclp_fn_wrap_rad_,S)(a[0],&out); break; \
    case OP_WRAP_DEG: rc=CAT(vclp_fn_wrap_deg_,S)(a[0],&out); break; \
    case OP_GAIN_OFFSET: rc=CAT(vclp_fn_gain_offset_,S)(a[0],a[1],a[2],&out); break; \
    } \
    if (rc!=VCLP_FN_OK || !isfinite(out) || fabs((double)out-(double)V[i].expected)>(double)V[i].tolerance) { \
      fprintf(stderr,"%s vector %zu op %d status %d got %.17g expected %.17g tol %.17g\n",#S,i,(int)V[i].op,(int)rc,(double)out,(double)V[i].expected,(double)V[i].tolerance); return 1; \
    } \
  } \
  printf("%s: %zu independent oracle vectors passed\n",#S,count); return 0; \
}
RUN(float,f32,vectors_f32)
RUN(double,f64,vectors_f64)
int main(int argc,char **argv) {
  if(argc!=2) return 2;
  if(strcmp(argv[1],"f32")==0) return run_f32();
  if(strcmp(argv[1],"f64")==0) return run_f64();
  return 2;
}
