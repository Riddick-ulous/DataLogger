#include "vclp/functions/functions.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x) do { if (!(x)) { fprintf(stderr,"%s:%d: %s\n",__FILE__,__LINE__,#x); return 1; } } while (0)
#define OK(x) CHECK((x)==VCLP_FN_OK)
#define SAME(a,b) CHECK(memcmp(&(a),&(b),sizeof(a))==0)
#define CLOSE(a,b,t) CHECK(fabs((a)-(b))<=(t))

static int running(void)
{
    vclp_fn_running_t s={0}, other={0}; vclp_fn_running_result_t r={0};
    CHECK(vclp_fn_running_step_f64(&s,1)==VCLP_FN_NOT_INITIALIZED);
    CHECK(vclp_fn_running_reset(&s)==VCLP_FN_NOT_INITIALIZED);
    OK(vclp_fn_running_init(&s)); OK(vclp_fn_running_init(&other));
    CHECK(vclp_fn_running_get(&s,&r)==VCLP_FN_DOMAIN);
    OK(vclp_fn_running_step_f32(&s,2)); OK(vclp_fn_running_get(&s,&r));
    CHECK(r.count==1 && r.mean==2 && r.variance==0 && r.stddev==0 && r.rms==2 && !r.sample_valid && r.sample_variance==0 && r.sample_stddev==0);
    OK(vclp_fn_running_step_f64(&s,4)); OK(vclp_fn_running_get(&s,&r));
    CHECK(r.count==2 && r.mean==3 && r.variance==1 && r.stddev==1 && r.sample_valid && r.sample_variance==2 && r.minimum==2 && r.maximum==4);
    CLOSE(r.rms,sqrt(10.0),1e-14); CLOSE(r.sample_stddev,sqrt(2.0),1e-14);
    OK(vclp_fn_running_step_f64(&other,-8)); CHECK(other.count==1 && s.count==2);
    OK(vclp_fn_running_reset(&s));
    /* Large offset + small exactly representable variance, 1M updates. */
    for (unsigned i=0;i<1000000u;++i) OK(vclp_fn_running_step_f64(&s,1e15+(i%2u?0.25:-0.25)));
    OK(vclp_fn_running_get(&s,&r)); CHECK(r.count==1000000u && r.mean==1e15);
    CLOSE(r.variance,0.0625,1e-12); CLOSE(r.stddev,0.25,1e-11);
    OK(vclp_fn_running_reset(&s));
    for (unsigned i=0;i<100000u;++i) OK(vclp_fn_running_step_f32(&s,10000000.0f+(i%2u?1.0f:-1.0f)));
    OK(vclp_fn_running_get(&s,&r)); CHECK(r.mean==10000000.0); CLOSE(r.variance,1.0,1e-12);
    OK(vclp_fn_running_reset(&s)); OK(vclp_fn_running_step_f64(&s,DBL_MAX));
    OK(vclp_fn_running_step_f64(&s,DBL_MAX)); OK(vclp_fn_running_get(&s,&r));
    CHECK(r.mean==DBL_MAX && r.rms==DBL_MAX && r.variance==0);
    OK(vclp_fn_running_reset(&s)); OK(vclp_fn_running_step_f64(&s,DBL_TRUE_MIN));
    OK(vclp_fn_running_get(&s,&r)); CHECK(r.rms==DBL_TRUE_MIN && r.mean==DBL_TRUE_MIN);
    OK(vclp_fn_running_reset(&s));
    for (unsigned i=0;i<1000u;++i) OK(vclp_fn_running_step_f64(&s,i%2u?8e153:-8e153));
    OK(vclp_fn_running_get(&s,&r)); CLOSE(r.variance/6.4e307,1,1e-13); CLOSE(r.stddev/8e153,1,1e-13);
    OK(vclp_fn_running_reset(&s)); OK(vclp_fn_running_step_f64(&s,-1e-200)); OK(vclp_fn_running_step_f64(&s,1e-200));
    OK(vclp_fn_running_get(&s,&r)); CHECK(r.variance==0); CLOSE(r.stddev/1e-200,1,1e-13);
    OK(vclp_fn_running_reset(&s)); OK(vclp_fn_running_step_f64(&s,1e150)); OK(vclp_fn_running_step_f64(&s,-1e150)); OK(vclp_fn_running_step_f64(&s,1));
    OK(vclp_fn_running_get(&s,&r)); CLOSE(r.mean,1.0/3,1e-15);
    return 0;
}
static int windows(void)
{
    float a[3]={0}; vclp_fn_moving_f32_t m={0}; vclp_fn_moving_result_t r={0};
    vclp_fn_minmax_node_f32_t tree[8]; vclp_fn_minmax_f32_t t={0}; vclp_fn_minmax_result_t mm={0};
    CHECK(vclp_fn_minmax_workspace_count(0)==0 && vclp_fn_minmax_workspace_count(65537)==0);
    CHECK(vclp_fn_minmax_workspace_count(1)==2 && vclp_fn_minmax_workspace_count(3)==8 && vclp_fn_minmax_workspace_count(65536)==131072);
    OK(vclp_fn_moving_init_f32(&m,a,3,3,16)); OK(vclp_fn_minmax_init_f32(&t,tree,8,3));
    CHECK(vclp_fn_moving_get_f32(&m,&r)==VCLP_FN_DOMAIN && vclp_fn_minmax_get_f32(&t,&mm)==VCLP_FN_DOMAIN);
    const float seq[]={-5,0,4,8,-2,-2,1};
    for (size_t i=0;i<sizeof(seq)/sizeof(seq[0]);++i) {
        OK(vclp_fn_moving_step_f32(&m,seq[i])); OK(vclp_fn_minmax_step_f32(&t,seq[i]));
        OK(vclp_fn_moving_get_f32(&m,&r)); OK(vclp_fn_minmax_get_f32(&t,&mm));
        size_t start=i>=2?i-2:0; double sum=0,sq=0,lo=seq[start],hi=lo;
        for (size_t j=start;j<=i;++j) { double x=seq[j]; sum+=x; sq+=x*x; if (x<lo) lo=x; if(x>hi) hi=x; }
        double n=(double)(i-start+1); CLOSE(r.mean,sum/n,1e-14); CLOSE(r.rms,sqrt(sq/n),1e-14);
        CHECK(mm.minimum==lo && mm.maximum==hi && mm.count==r.count && r.count==(uint32_t)n);
    }
    OK(vclp_fn_moving_reset_f32(&m)); OK(vclp_fn_minmax_reset_f32(&t));
    OK(vclp_fn_moving_step_f32(&m,-3)); OK(vclp_fn_minmax_step_f32(&t,-3));
    OK(vclp_fn_moving_get_f32(&m,&r)); OK(vclp_fn_minmax_get_f32(&t,&mm)); CHECK(r.mean==-3 && r.rms==3 && r.count==1 && mm.minimum==-3 && mm.maximum==-3);
    /* Repeated ring wraps; small RMS must recover after dominant samples expire. */
    double b[5]; vclp_fn_moving_f64_t d={0}; OK(vclp_fn_moving_init_f64(&d,b,5,5,1));
    for (unsigned i=0;i<200000u;++i) {
        double x=i%10u<5u?((i%5u==0)?1.0:-1e-100):1e-100;
        OK(vclp_fn_moving_step_f64(&d,x));
        if(i%10u==7u) { OK(vclp_fn_moving_get_f64(&d,&r)); CLOSE(r.rms,1e-100,1e-112); CLOSE(r.mean,2e-101,1e-112); }
    }
    /* Maximum window, non-padded tree, rollover and extreme values. */
    uint32_t cap=VCLP_FN_MAX_WINDOW;
    double *buf=(double*)malloc((size_t)cap*sizeof(*buf));
    size_t nodes=vclp_fn_minmax_workspace_count(cap);
    vclp_fn_minmax_node_f64_t *tr=(vclp_fn_minmax_node_f64_t*)malloc(nodes*sizeof(*tr));
    CHECK(buf && tr); vclp_fn_minmax_f64_t w={0};
    OK(vclp_fn_moving_init_f64(&d,buf,cap,cap,2)); OK(vclp_fn_minmax_init_f64(&w,tr,nodes,cap));
    OK(vclp_fn_moving_step_f64(&d,-2)); OK(vclp_fn_minmax_step_f64(&w,-2));
    for(uint32_t i=0;i<cap;++i) { OK(vclp_fn_moving_step_f64(&d,1)); OK(vclp_fn_minmax_step_f64(&w,1)); }
    OK(vclp_fn_moving_get_f64(&d,&r)); OK(vclp_fn_minmax_get_f64(&w,&mm));
    CHECK(r.count==cap && r.mean==1 && r.rms==1 && mm.minimum==1 && mm.maximum==1 && mm.count==cap);
    free(buf); free(tr);
    double one[1]; vclp_fn_minmax_node_f64_t two[2];
    OK(vclp_fn_moving_init_f64(&d,one,1,1,DBL_MAX)); OK(vclp_fn_minmax_init_f64(&w,two,2,1));
    OK(vclp_fn_moving_step_f64(&d,-DBL_MAX)); OK(vclp_fn_minmax_step_f64(&w,-DBL_MAX));
    OK(vclp_fn_moving_get_f64(&d,&r)); OK(vclp_fn_minmax_get_f64(&w,&mm)); CHECK(r.mean==-DBL_MAX && r.rms==DBL_MAX && mm.minimum==-DBL_MAX && mm.maximum==-DBL_MAX);
    return 0;
}
static int events(void)
{
    vclp_fn_edge_t e={0}; vclp_fn_edge_result_t r={0};
    CHECK(vclp_fn_edge_step(&e,1,&r)==VCLP_FN_NOT_INITIALIZED);
    OK(vclp_fn_edge_init(&e,0)); OK(vclp_fn_edge_step(&e,1,&r)); CHECK(r.value==1 && r.rising && !r.falling);
    OK(vclp_fn_edge_step(&e,1,&r)); CHECK(r.value==1 && !r.rising && !r.falling);
    OK(vclp_fn_edge_step(&e,0,&r)); CHECK(r.value==0 && !r.rising && r.falling);
    OK(vclp_fn_edge_reset(&e,1)); OK(vclp_fn_edge_step(&e,0,&r)); CHECK(r.falling);
    vclp_fn_debounce_t d={0}; CHECK(vclp_fn_debounce_reset(&d,0)==VCLP_FN_NOT_INITIALIZED);
    OK(vclp_fn_debounce_init(&d,0,3,2));
    const uint32_t seq[]={1,1,0,1,1,1,0,1,0,0,0,1,1,1};
    const uint32_t val[]={0,0,0,0,0,1,1,1,1,0,0,0,0,1};
    uint32_t last=0;
    for(size_t i=0;i<sizeof(seq)/sizeof(seq[0]);++i) {
        OK(vclp_fn_debounce_step(&d,seq[i],&r)); CHECK(r.value==val[i] && r.rising==(last==0 && val[i]==1) && r.falling==(last==1 && val[i]==0)); last=val[i];
    }
    OK(vclp_fn_debounce_reset(&d,0)); CHECK(d.pending==0 && d.rise_samples==3 && d.fall_samples==2);
    OK(vclp_fn_debounce_init(&d,1,1,1)); OK(vclp_fn_debounce_step(&d,0,&r)); CHECK(r.falling); OK(vclp_fn_debounce_step(&d,1,&r)); CHECK(r.rising);
    vclp_fn_peak_t p={0}; vclp_fn_peak_result_t pr={0};
    OK(vclp_fn_peak_init(&p,3));
    const double x[]={9,4,1,2,2,1,3,5,5,5,4,1,3,2,8};
    for(uint32_t i=0;i<sizeof(x)/sizeof(x[0]);++i) {
        if(i%2u) OK(vclp_fn_peak_step_f32(&p,(float)x[i],&pr)); else OK(vclp_fn_peak_step_f64(&p,x[i],&pr));
        if(i==10) CHECK(pr.found && pr.index==7 && pr.value==5);
        else if(i==13) CHECK(pr.found && pr.index==12 && pr.value==3);
        else CHECK(!pr.found && pr.index==0 && pr.value==0);
    }
    OK(vclp_fn_peak_reset(&p)); CHECK(p.count==0 && p.min_height==3); OK(vclp_fn_peak_step_f64(&p,1,&pr)); CHECK(!pr.found);
    return 0;
}
static int limits(void)
{
    vclp_fn_running_t s={0}, before; vclp_fn_running_result_t r={0}, rb;
    OK(vclp_fn_running_init(&s)); OK(vclp_fn_running_step_f64(&s,DBL_MAX));
    memcpy(&before,&s,sizeof s); CHECK(vclp_fn_running_step_f64(&s,-DBL_MAX)==VCLP_FN_OVERFLOW); SAME(s,before);
    CHECK(vclp_fn_running_step_f32(&s,NAN)==VCLP_FN_NONFINITE); SAME(s,before);
    CHECK(vclp_fn_running_get(&s,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(vclp_fn_running_get(&s,(vclp_fn_running_result_t*)(void*)&s)==VCLP_FN_INVALID_ARGUMENT); SAME(s,before);
    /* White-box counter boundary, equivalent constant-valued history. */
    s.count=UINT32_MAX-1u; s.scaled_sum.sum=(DBL_MAX/s.scale)*(double)s.count; s.squares.sum=(DBL_MAX/s.scale)*(DBL_MAX/s.scale)*(double)s.count;
    OK(vclp_fn_running_step_f64(&s,DBL_MAX)); OK(vclp_fn_running_get(&s,&r)); CHECK(r.count==UINT32_MAX && r.rms==DBL_MAX);
    memcpy(&before,&s,sizeof s); CHECK(vclp_fn_running_step_f64(&s,DBL_MAX)==VCLP_FN_OVERFLOW); SAME(s,before);
    OK(vclp_fn_running_reset(&s)); memcpy(&rb,&r,sizeof r); CHECK(vclp_fn_running_get(&s,&r)==VCLP_FN_DOMAIN); SAME(r,rb);
    OK(vclp_fn_running_step_f64(&s,-1e154)); OK(vclp_fn_running_step_f64(&s,1e154));
    memcpy(&before,&s,sizeof s); CHECK(vclp_fn_running_get(&s,&r)==VCLP_FN_OVERFLOW); SAME(s,before); SAME(r,rb);
    double buf[8]={0}, copy[8]; vclp_fn_moving_f64_t m={0}, mb;
    vclp_fn_moving_result_t mr={0}, mr0;
    CHECK(vclp_fn_moving_init_f64(&m,buf,7,8,1)==VCLP_FN_DOMAIN && !m.initialized);
    CHECK(vclp_fn_moving_init_f64(&m,buf,8,8,INFINITY)==VCLP_FN_NONFINITE);
    CHECK(vclp_fn_moving_init_f64(&m,(double*)(void*)&m,8,8,1)==VCLP_FN_INVALID_ARGUMENT);
    OK(vclp_fn_moving_init_f64(&m,buf,8,8,1)); OK(vclp_fn_moving_step_f64(&m,0.5));
    memcpy(&mb,&m,sizeof m); memcpy(copy,buf,sizeof buf);
    CHECK(vclp_fn_moving_step_f64(&m,2)==VCLP_FN_DOMAIN); SAME(m,mb); SAME(buf,copy);
    CHECK(vclp_fn_moving_step_f64(&m,NAN)==VCLP_FN_NONFINITE); SAME(m,mb); SAME(buf,copy);
    CHECK(vclp_fn_moving_step_f64(&m,1e-200)==VCLP_FN_DOMAIN); SAME(m,mb); SAME(buf,copy);
    CHECK(vclp_fn_moving_init_f64(&m,buf,8,0,1)==VCLP_FN_DOMAIN); SAME(m,mb);
    CHECK(vclp_fn_moving_get_f64(&m,(vclp_fn_moving_result_t*)(void*)buf)==VCLP_FN_INVALID_ARGUMENT); SAME(buf,copy);
    OK(vclp_fn_moving_reset_f64(&m)); memcpy(&mr0,&mr,sizeof mr); CHECK(vclp_fn_moving_get_f64(&m,&mr)==VCLP_FN_DOMAIN); SAME(mr,mr0);
    vclp_fn_minmax_node_f64_t tree[8],tc[8]; vclp_fn_minmax_f64_t t={0},tb;
    CHECK(vclp_fn_minmax_init_f64(&t,tree,7,3)==VCLP_FN_DOMAIN);
    OK(vclp_fn_minmax_init_f64(&t,tree,8,3)); OK(vclp_fn_minmax_step_f64(&t,1));
    memcpy(tc,tree,sizeof tree); memcpy(&tb,&t,sizeof t);
    CHECK(vclp_fn_minmax_step_f64(&t,INFINITY)==VCLP_FN_NONFINITE); SAME(t,tb); SAME(tree,tc);
    CHECK(vclp_fn_minmax_get_f64(&t,(vclp_fn_minmax_result_t*)(void*)tree)==VCLP_FN_INVALID_ARGUMENT); SAME(tree,tc);
    vclp_fn_edge_t e={0}; vclp_fn_edge_result_t er={9,9,9}; OK(vclp_fn_edge_init(&e,0));
    CHECK(vclp_fn_edge_step(&e,2,&er)==VCLP_FN_DOMAIN && e.value==0 && er.value==9);
    CHECK(vclp_fn_edge_reset(&e,2)==VCLP_FN_DOMAIN && e.value==0);
    vclp_fn_debounce_t d={0},db; OK(vclp_fn_debounce_init(&d,0,UINT32_MAX,1));
    d.pending=UINT32_MAX-1u; OK(vclp_fn_debounce_step(&d,1,&er)); CHECK(er.rising && d.pending==0);
    memcpy(&db,&d,sizeof d); CHECK(vclp_fn_debounce_step(&d,3,&er)==VCLP_FN_DOMAIN); SAME(d,db);
    CHECK(vclp_fn_debounce_init(&d,0,0,1)==VCLP_FN_DOMAIN); SAME(d,db);
    vclp_fn_peak_t p={0},pb; vclp_fn_peak_result_t pr={1,2,3},prb;
    OK(vclp_fn_peak_init(&p,0)); OK(vclp_fn_peak_step_f64(&p,1,&pr)); p.count=UINT32_MAX;
    memcpy(&pb,&p,sizeof p); memcpy(&prb,&pr,sizeof pr);
    CHECK(vclp_fn_peak_step_f64(&p,2,&pr)==VCLP_FN_OVERFLOW); SAME(p,pb); SAME(pr,prb);
    CHECK(vclp_fn_peak_step_f32(&p,NAN,&pr)==VCLP_FN_NONFINITE); SAME(p,pb); SAME(pr,prb);
    CHECK(vclp_fn_peak_init(&p,NAN)==VCLP_FN_NONFINITE); SAME(p,pb);
    return 0;
}
int main(int argc,char **argv)
{
    if(argc!=2) return 2;
    if(!strcmp(argv[1],"running")) return running();
    if(!strcmp(argv[1],"windows")) return windows();
    if(!strcmp(argv[1],"events")) return events();
    if(!strcmp(argv[1],"limits")) return limits();
    return 2;
}
