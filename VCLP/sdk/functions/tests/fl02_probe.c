/* Independent oracle drives this process with quantized samples on stdin. */
#include "vclp/functions/functions.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define TRY(x) do { if ((x)!=VCLP_FN_OK) { fprintf(stderr,"%s failed\n",#x); return 1; } } while(0)
#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define WINDOW(T,S) \
static int CAT(window_,S)(uint32_t cap,double max_abs) { \
    size_t nodes=vclp_fn_minmax_workspace_count(cap); \
    T *buf=(T*)calloc(cap,sizeof(T)); \
    CAT(CAT(vclp_fn_minmax_node_,S),_t) *tree=calloc(nodes,sizeof(*tree)); \
    if(!buf || !tree || !nodes) { free(buf); free(tree); return 1; } \
    CAT(CAT(vclp_fn_moving_,S),_t) m={0}; CAT(CAT(vclp_fn_minmax_,S),_t) t={0}; \
    TRY(CAT(vclp_fn_moving_init_,S)(&m,buf,cap,cap,max_abs)); TRY(CAT(vclp_fn_minmax_init_,S)(&t,tree,nodes,cap)); \
    char line[128]; while(fgets(line,sizeof(line),stdin)) { \
        T x=(T)strtod(line,NULL); vclp_fn_moving_result_t r; vclp_fn_minmax_result_t mm; \
        TRY(CAT(vclp_fn_moving_step_,S)(&m,x)); TRY(CAT(vclp_fn_minmax_step_,S)(&t,x)); \
        TRY(CAT(vclp_fn_moving_get_,S)(&m,&r)); TRY(CAT(vclp_fn_minmax_get_,S)(&t,&mm)); \
        printf("%u,%.17g,%.17g,%.17g,%.17g\n",(unsigned)r.count,r.mean,r.rms,mm.minimum,mm.maximum); \
    } free(buf); free(tree); return 0; \
}
WINDOW(float,f32)
WINDOW(double,f64)
int main(int argc,char **argv) {
    if(argc<3 || (strcmp(argv[2],"f32") && strcmp(argv[2],"f64"))) return 2;
    int f32=!strcmp(argv[2],"f32");
    if(!strcmp(argv[1],"window") && argc==5) {
        uint32_t cap=(uint32_t)strtoul(argv[3],NULL,10); double max_abs=strtod(argv[4],NULL);
        return f32?window_f32(cap,max_abs):window_f64(cap,max_abs);
    }
    if(strcmp(argv[1],"running") || argc!=3) return 2;
    vclp_fn_running_t s={0}; TRY(vclp_fn_running_init(&s)); char line[128];
    while(fgets(line,sizeof(line),stdin)) {
        double x=strtod(line,NULL); vclp_fn_running_result_t r;
        if(f32) { TRY(vclp_fn_running_step_f32(&s,(float)x)); } else { TRY(vclp_fn_running_step_f64(&s,x)); }
        TRY(vclp_fn_running_get(&s,&r));
        printf("%u,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%u\n",(unsigned)r.count,r.mean,r.variance,r.stddev,r.sample_variance,r.sample_stddev,r.rms,r.minimum,r.maximum,(unsigned)r.sample_valid);
    }
    return 0;
}
