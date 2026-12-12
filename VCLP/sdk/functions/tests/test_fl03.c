#include "vclp/functions/functions.h"
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <float.h>
#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define CHECK(x) do { if(!(x)) { fprintf(stderr,"%s:%d: %s\n",__FILE__,__LINE__,#x); return 1; } } while(0)
#define OK(x) CHECK((x)==VCLP_FN_OK)
#define T float
#define S f32
#define MAXVAL FLT_MAX
#define TINY FLT_TRUE_MIN
#define EPS 3e-5
#define SCAN "%f"
#define NEXT nextafterf
#include "fl03_test_impl.inc"
#undef T
#undef S
#undef MAXVAL
#undef TINY
#undef EPS
#undef SCAN
#undef NEXT
#define T double
#define S f64
#define MAXVAL DBL_MAX
#define TINY DBL_TRUE_MIN
#define EPS 2e-12
#define SCAN "%lf"
#define NEXT nextafter
#include "fl03_test_impl.inc"
int main(int argc,char **argv) {
    if(argc==2 && !strcmp(argv[1],"scalar")) return scalar_f32()||scalar_f64();
    if(argc==2 && !strcmp(argv[1],"iir")) return iir_f32()||iir_f64();
    if(argc==2 && !strcmp(argv[1],"fir")) return fir_f32()||fir_f64();
    if(argc==2 && !strcmp(argv[1],"long")) return long_f32()||long_f64();
    if(argc==3 && !strcmp(argv[1],"probe")) return !strcmp(argv[2],"f32")?probe_f32():(!strcmp(argv[2],"f64")?probe_f64():2);
    return 2;
}
