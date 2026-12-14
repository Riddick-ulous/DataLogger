#ifndef VCLP_FL02_INTERNAL_H
#define VCLP_FL02_INTERNAL_H
#include <math.h>
#include <stdint.h>
#include <stddef.h>
/* Flat-address targets with uintptr_t; caller supplies live aligned objects. */
static inline int fl02_overlap(const void *a, size_t na, const void *b, size_t nb)
{
    uintptr_t x=(uintptr_t)a, y=(uintptr_t)b;
    return x<=y ? y-x<na : x-y<nb;
}
static inline int32_t fl02_marker(uint32_t marker)
{
    return marker==1 ? VCLP_FN_OK : (marker==0 ? VCLP_FN_NOT_INITIALIZED : VCLP_FN_DOMAIN);
}
#endif
