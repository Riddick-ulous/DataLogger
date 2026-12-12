#ifndef VCLP_FUNCTIONS_TYPES_H
#define VCLP_FUNCTIONS_TYPES_H
#include <stdint.h>
#include <float.h>
#include <limits.h>

/* Source-library contract, NOT the Application ABI. */
#define VCLP_FN_VERSION_MAJOR 0
#define VCLP_FN_VERSION_MINOR 1
#define VCLP_FN_VERSION_PATCH 0

#if CHAR_BIT != 8 || FLT_RADIX != 2 || FLT_MANT_DIG != 24 || FLT_MIN_EXP != -125 || FLT_MAX_EXP != 128 || DBL_MANT_DIG != 53 || DBL_MIN_EXP != -1021 || DBL_MAX_EXP != 1024
#error "VCLP functions require binary32 float and binary64 double"
#endif
#if defined(FLT_EVAL_METHOD) && FLT_EVAL_METHOD != 0
#error "VCLP functions require evaluation in the declared floating-point type"
#endif
#if defined(__FAST_MATH__) || (defined(_M_FP_FAST) && _M_FP_FAST)
#error "VCLP functions require finite-value checks and non-fast-math semantics"
#endif
#ifdef __cplusplus
static_assert(sizeof(float) == 4 && sizeof(double) == 8, "VCLP float sizes");
extern "C" {
#else
_Static_assert(sizeof(float) == 4 && sizeof(double) == 8, "VCLP float sizes");
#endif

typedef int32_t vclp_fn_status_t;
enum {
    VCLP_FN_OK = 0,
    VCLP_FN_INVALID_ARGUMENT = -1,
    VCLP_FN_NONFINITE = -2,
    VCLP_FN_DOMAIN = -3,
    VCLP_FN_OVERFLOW = -4,
    VCLP_FN_NOT_INITIALIZED = -5
};

typedef uint32_t vclp_fn_range_policy_t;
enum { VCLP_FN_REJECT = 0, VCLP_FN_CLAMP = 1 };

#ifdef __cplusplus
}
#endif
#endif
