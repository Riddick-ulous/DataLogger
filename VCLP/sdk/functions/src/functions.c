#include "vclp/functions/functions.h"
#include <math.h>
#include <stddef.h>

/* Instantiated twice from one typed implementation. No dynamic dispatch. */
#define FN_SUFFIX f32
#define FN_T float
#define FN_MAX FLT_MAX
#define FN_PI VCLP_FN_PI_F32
#define FN_ABS fabsf
#define FN_MOD fmodf
#include "functions_impl.inc"
#undef FN_SUFFIX
#undef FN_T
#undef FN_MAX
#undef FN_PI
#undef FN_ABS
#undef FN_MOD

#define FN_SUFFIX f64
#define FN_T double
#define FN_MAX DBL_MAX
#define FN_PI VCLP_FN_PI_F64
#define FN_ABS fabs
#define FN_MOD fmod
#include "functions_impl.inc"
#undef FN_SUFFIX
#undef FN_T
#undef FN_MAX
#undef FN_PI
#undef FN_ABS
#undef FN_MOD
