#include "vclp/functions/control.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstdlib>
namespace {
using Clock=std::chrono::steady_clock;
constexpr unsigned batches=21, calls=20000;
volatile double sink=0;
bool first=true;
template<class Op> void bench(const char *name,Op op) {
    std::array<double,batches> times{};
    for(unsigned b=0;b<=batches;++b) {
        double sum=0; int rc=0;auto start=Clock::now();
        for(unsigned k=0;k<calls;++k){double v=0;rc|=op(k,v);sum+=v;}
        auto end=Clock::now();sink=sum;
        if(rc){std::fprintf(stderr,"%s status %d\n",name,rc);std::exit(1);}
        if(b)times[b-1]=std::chrono::duration<double,std::nano>(end-start).count()/calls;
    }
    std::sort(times.begin(),times.end());
    std::printf("%s{\"operation\":\"%s\",\"median_ns\":%.6f,\"p95_ns\":%.6f,\"max_batch_mean_ns\":%.6f}",first?"":",",name,times[10],times[19],times[20]); first=false;
}
#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define TY(a,S) CAT(CAT(a,S),_t)
#define RUN(T,S) \
void CAT(run_,S)(){ \
    TY(vclp_fn_pid_config_,S) c{};c.kp=T(1.3);c.ki=T(.6);c.kd=T(.08);c.dt=T(.001);c.derivative_tau=T(.03);c.beta=T(.8);c.kaw=T(5);c.u_min=T(-1);c.u_max=T(2);c.i_min=T(-3);c.i_max=T(3);c.method=2;c.anti_windup=2; \
    TY(vclp_fn_pid_prepared_,S) p{},p2{};TY(vclp_fn_pid_,S) s{};TY(vclp_fn_pid_input_,S) in{};TY(vclp_fn_pid_output_,S) out{}; \
    if(CAT(vclp_fn_pid_prepare_,S)(&c,&p)||CAT(vclp_fn_pid_init_,S)(&s,&p,0,0,0,0))std::exit(1); \
    c.kp=T(1.4);if(CAT(vclp_fn_pid_prepare_,S)(&c,&p2))std::exit(1); \
    bench("prepare_" #S,[&](unsigned k,double &v){c.derivative_tau=T(.01)+T(k%32)*T(.001);auto rc=CAT(vclp_fn_pid_prepare_,S)(&c,&p);v=p.alpha;return rc;}); \
    bench("init_" #S,[&](unsigned k,double &v){auto rc=CAT(vclp_fn_pid_init_,S)(&s,&p,T(k%8),0,0,0);v=s.previous_r;return rc;}); \
    bench("reconfigure_" #S,[&](unsigned k,double &v){auto rc=CAT(vclp_fn_pid_reconfigure_,S)(&s,k%2?&p:&p2,VCLP_FN_CONTROL_TRACK_NEXT);v=s.config.c.kp;return rc;}); \
    bench("step_pid_" #S,[&](unsigned k,double &v){in.setpoint=T(k%128)*T(.02)-T(1);in.measurement=T(k%64)*T(.01);in.external_valid=s.next_sequence!=0;in.realized_sequence=s.next_sequence?s.next_sequence-1:0;in.realized_previous=out.limited;auto rc=CAT(vclp_fn_pid_step_,S)(&s,&in,&out);v=out.limited;return rc;}); \
    in.external_valid=0;in.mode=VCLP_FN_CONTROL_MANUAL; \
    bench("step_manual_" #S,[&](unsigned k,double &v){in.manual=T(k%64)*T(.02);auto rc=CAT(vclp_fn_pid_step_,S)(&s,&in,&out);v=out.i;return rc;}); \
    c.ki=0;c.kd=0; if(CAT(vclp_fn_pid_prepare_,S)(&c,&p)||CAT(vclp_fn_pid_init_,S)(&s,&p,0,0,0,0))std::exit(1);in.mode=0; \
    bench("step_p_" #S,[&](unsigned k,double &v){in.setpoint=T(k%128)*T(.02)-T(1);auto rc=CAT(vclp_fn_pid_step_,S)(&s,&in,&out);v=out.limited;return rc;}); \
}
RUN(float,f32)
RUN(double,f64)
}
int main(){
    std::printf("{\"batches\":%u,\"calls_per_batch\":%u,\"state_bytes\":{\"f32\":%zu,\"f64\":%zu},\"prepared_bytes\":{\"f32\":%zu,\"f64\":%zu},\"input_bytes\":{\"f32\":%zu,\"f64\":%zu},\"output_bytes\":{\"f32\":%zu,\"f64\":%zu},\"workspace_bytes\":0,\"measurements\":[",batches,calls,sizeof(vclp_fn_pid_f32_t),sizeof(vclp_fn_pid_f64_t),sizeof(vclp_fn_pid_prepared_f32_t),sizeof(vclp_fn_pid_prepared_f64_t),sizeof(vclp_fn_pid_input_f32_t),sizeof(vclp_fn_pid_input_f64_t),sizeof(vclp_fn_pid_output_f32_t),sizeof(vclp_fn_pid_output_f64_t));
    run_f32();run_f64();std::puts("]}");return 0;
}
