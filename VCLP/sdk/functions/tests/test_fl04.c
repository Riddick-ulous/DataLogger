#include "vclp/functions/control.h"
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <stddef.h>
#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define F(a) CAT(a,S)
#define TYPE(a) CAT(F(a),_t)
#define CFG TYPE(vclp_fn_pid_config_)
#define PREP TYPE(vclp_fn_pid_prepared_)
#define STATE TYPE(vclp_fn_pid_)
#define INPUT TYPE(vclp_fn_pid_input_)
#define OUTPUT TYPE(vclp_fn_pid_output_)
#define REQUIRE(x) do { if(!(x)) { fprintf(stderr,"%s:%d: %s\n",__FILE__,__LINE__,#x); return 1; } } while(0)
#define S f32
#define T float
#define MAX FLT_MAX
#define EPS 1e-5
#include "fl04_test_impl.inc"
#undef S
#undef T
#undef MAX
#undef EPS
#define S f64
#define T double
#define MAX DBL_MAX
#define EPS 1e-12
#include "fl04_test_impl.inc"
int main(int argc,char **argv) {
    if(argc!=2) return 2;
    if(!strcmp(argv[1],"modes")) return modes_f32()||modes_f64();
    if(!strcmp(argv[1],"limits")) return limits_f32()||limits_f64();
    if(!strcmp(argv[1],"errors")) return errors_f32()||errors_f64();
    if(!strcmp(argv[1],"long")) return long_f32()||long_f64();
    if(!strcmp(argv[1],"probe-f32")) return probe_f32();
    if(!strcmp(argv[1],"probe-f64")) return probe_f64();
    return 2;
}
