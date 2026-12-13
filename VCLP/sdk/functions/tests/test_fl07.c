#include "vclp/functions/conditioning.h"
#include "vclp/functions/math.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>
#define CHECK(x) do { if(!(x)){fprintf(stderr,"%s:%d: %s\n",__FILE__,__LINE__,#x);exit(1);} } while(0)
#define T float
#define S f32
#define MAX_T FLT_MAX
#define TOL 2e-5
#include "fl07_test_impl.inc"
#undef T
#undef S
#undef MAX_T
#undef TOL
#define T double
#define S f64
#define MAX_T DBL_MAX
#define TOL 1e-12
#include "fl07_test_impl.inc"
#undef T
#undef S
#undef MAX_T
#undef TOL
int main(int argc,char **argv){
 if(argc<2)return 2;
 if(!strcmp(argv[1],"probe_f32")){probe_f32();return 0;}
 if(!strcmp(argv[1],"probe_f64")){probe_f64();return 0;}
 #define RUN(n) if(!strcmp(argv[1],#n)){n##_f32();n##_f64();return 0;}
 RUN(lookup) RUN(quality) RUN(fallback) RUN(monitor) RUN(vote) RUN(errors)
 return 2;
}
