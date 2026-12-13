#include "vclp/functions/functions.h"
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <float.h>
#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define CHECK(x) do { if(!(x)) { fprintf(stderr,"%s:%d: %s\n",__FILE__,__LINE__,#x); return 1; } } while(0)
#define OK(call, expected) do { CHECK((call)==VCLP_FN_OK); CHECK(out==(expected)); } while(0)
#define ERR(call, code) do { out=(T)123; CHECK((call)==(code)); CHECK(out==(T)123); } while(0)
#define SUFFIX f32
#define T float
#define MAX FLT_MAX
#define MIN FLT_MIN
#define TRUE_MIN FLT_TRUE_MIN
#define PI VCLP_FN_PI_F32
#define NEXT nextafterf
#include "unit_impl.inc"
#undef SUFFIX
#undef T
#undef MAX
#undef MIN
#undef TRUE_MIN
#undef PI
#undef NEXT
#define SUFFIX f64
#define T double
#define MAX DBL_MAX
#define MIN DBL_MIN
#define TRUE_MIN DBL_TRUE_MIN
#define PI VCLP_FN_PI_F64
#define NEXT nextafter
#include "unit_impl.inc"
int main(int argc,char **argv) {
    if(argc!=2) return 2;
    if(strcmp(argv[1],"math")==0) return math_f32() || math_f64();
    if(strcmp(argv[1],"errors")==0) return errors_f32() || errors_f64();
    if(strcmp(argv[1],"hysteresis")==0) return hyst_f32() || hyst_f64();
    if(strcmp(argv[1],"extremes")==0) return extremes_f32() || extremes_f64();
    return 2;
}
