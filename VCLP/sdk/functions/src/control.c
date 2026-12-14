#include "vclp/functions/control.h"
#include <math.h>
#include <stddef.h>
/* All cyclic arithmetic is in the declared profile, without contraction. */
#define T float
#define S f32
#include "control_impl.inc"
#undef T
#undef S
#define T double
#define S f64
#include "control_impl.inc"
#undef T
#undef S
