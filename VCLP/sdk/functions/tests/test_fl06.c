#include "vclp/functions/engineering.h"
#include <math.h>
#include <float.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x) do { if(!(x)) { fprintf(stderr,"%s:%d: %s\n",__FILE__,__LINE__,#x); exit(1); } } while(0)
#define T float
#define S f32
#define MAXVAL FLT_MAX
#define TOL 2e-6
#include "fl06_test_impl.inc"
#undef T
#undef S
#undef MAXVAL
#undef TOL
#define T double
#define S f64
#define MAXVAL DBL_MAX
#define TOL 2e-12
#include "fl06_test_impl.inc"
#undef T
#undef S
#undef MAXVAL
#undef TOL
int main(int argc,char **argv)
{
    CHECK(argc==2);
    if(!strcmp(argv[1],"f32")) return probe_f32();
    if(!strcmp(argv[1],"f64")) return probe_f64();
    if(!strcmp(argv[1],"vehicle")) {vehicle_f32();vehicle_f64();}
    else if(!strcmp(argv[1],"power")) {power_f32();power_f64();}
    else if(!strcmp(argv[1],"thermal")) {thermal_f32();thermal_f64();}
    else if(!strcmp(argv[1],"errors")) {errors_f32();errors_f64();}
    else if(!strcmp(argv[1],"long")) {long_f32();long_f64();}
    else CHECK(0);
    return 0;
}
