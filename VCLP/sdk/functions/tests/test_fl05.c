#include "vclp/functions/estimation.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>
#define CHECK(x) do { if(!(x)){fprintf(stderr,"%s:%d: %s\n",__FILE__,__LINE__,#x);exit(1);} } while(0)
#define T float
#define S f32
#define MAXVAL FLT_MAX
#define TOL 2e-6
#include "fl05_test_impl.inc"
#undef T
#undef S
#undef MAXVAL
#undef TOL
#define T double
#define S f64
#define MAXVAL DBL_MAX
#define TOL 1e-12
#include "fl05_test_impl.inc"
#undef T
#undef S
#undef MAXVAL
#undef TOL
int main(int argc,char **argv){
    if(argc==3&&!strcmp(argv[1],"probe"))return !strcmp(argv[2],"f32")?probe_f32():probe_f64();
    if(argc!=2)return 2;
    if(!strcmp(argv[1],"matrix")){matrix_f32();matrix_f64();}
    else if(!strcmp(argv[1],"errors")){errors_f32();errors_f64();}
    else if(!strcmp(argv[1],"quat")){quat_f32();quat_f64();}
    else if(!strcmp(argv[1],"long")){long_f32();long_f64();}
    else return 2;
    return 0;
}
