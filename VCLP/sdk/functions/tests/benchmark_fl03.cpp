#include "vclp/functions/functions.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <vector>
namespace {
constexpr unsigned batches=21;
volatile double sink=0;
bool first=true;
using Clock=std::chrono::steady_clock;
void require(vclp_fn_status_t rc) { if(rc!=VCLP_FN_OK) { std::fprintf(stderr,"status %d\n",int(rc)); std::exit(1); } }
template<class Call> void measure(const char *name,const char *profile,unsigned count,unsigned iterations,Call call) {
    std::array<double,batches> sample{};
    for(unsigned b=0;b<=batches;++b) {
        double sum=0; int32_t rc=0;
        auto start=Clock::now();
        for(unsigned i=0;i<iterations;++i) { double v=0; rc|=call(i,v); sum+=v; }
        auto end=Clock::now(); sink=sum; require(rc);
        if(b) sample[b-1]=std::chrono::duration<double,std::nano>(end-start).count()/iterations;
    }
    std::sort(sample.begin(),sample.end());
    std::printf("%s\n    {\"function\":\"%s\",\"profile\":\"%s\",\"count\":%u,\"calls_per_batch\":%u,\"median_ns_per_call\":%.6f,\"p95_ns_per_call\":%.6f,\"p99_ns_per_call\":%.6f,\"max_batch_mean_ns_per_call\":%.6f}",first?"":",",name,profile,count,iterations,sample[10],sample[19],sample[20],sample[20]); first=false;
}
#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define F0(n,s) vclp_fn_##n##_##s
#define F1(n,s) F0(n,s)
#define F(n) F1(n,S)
#define TYPE(n) CAT(F(n),_t)
#define BENCH(T,S) \
void CAT(bench_,S)() { \
    TYPE(smooth) s{}; TYPE(highpass) hp{}; TYPE(rate) r{}; TYPE(integrator) in{}; TYPE(diff) d{}; TYPE(leaky) l{}; TYPE(biquad) b{}; \
    TYPE(sos_coeff) c{}, cs[16]{}; TYPE(cascade) z{}; TYPE(fir) fir{}; T a=0,out=0; \
    const T dt=T(0.0005),tau=T(0.02); \
    auto x=[](unsigned i){return T(i%127u)/T(128);}; \
    auto config=[&](unsigned i){return T(i%2?0.25:0.125);}; \
    measure("pt1_alpha",#S,0,10000,[&](unsigned i,double&v){auto rc=F(pt1_alpha)(tau+x(i),dt,&a);v=a;return rc;}); \
    measure("highpass_pole",#S,0,10000,[&](unsigned i,double&v){auto rc=F(highpass_pole)(tau+x(i),dt,&a);v=a;return rc;}); \
    measure("smooth_init",#S,0,20000,[&](unsigned i,double&v){auto rc=F(smooth_init)(&s,config(i),x(i));v=s.y;return rc;}); \
    measure("smooth_reconfigure",#S,0,20000,[&](unsigned i,double&v){auto rc=F(smooth_reconfigure)(&s,config(i));v=s.alpha;return rc;}); \
    measure("smooth_step",#S,0,20000,[&](unsigned i,double&v){auto rc=F(smooth_step)(&s,x(i),&out);v=out;return rc;}); \
    measure("complementary_step",#S,0,20000,[&](unsigned i,double&v){auto rc=F(complementary_step)(&s,x(i),x(i+1),&out);v=out;return rc;}); \
    measure("highpass_init",#S,0,20000,[&](unsigned i,double&v){auto rc=F(highpass_init)(&hp,config(i),x(i),0);v=hp.x;return rc;}); \
    measure("highpass_reconfigure",#S,0,20000,[&](unsigned i,double&v){auto rc=F(highpass_reconfigure)(&hp,config(i));v=hp.pole;return rc;}); \
    measure("highpass_step",#S,0,20000,[&](unsigned i,double&v){auto rc=F(highpass_step)(&hp,x(i),&out);v=out;return rc;}); \
    measure("rate_init",#S,0,20000,[&](unsigned i,double&v){auto rc=F(rate_init)(&r,T(2)+x(i),T(3),dt,0);v=r.up;return rc;}); \
    measure("rate_reconfigure",#S,0,20000,[&](unsigned i,double&v){auto rc=F(rate_reconfigure)(&r,T(2)+x(i),T(3),dt);v=r.up;return rc;}); \
    measure("rate_step",#S,0,20000,[&](unsigned i,double&v){auto rc=F(rate_step)(&r,x(i),&out);v=out;return rc;}); \
    measure("integrator_init",#S,0,20000,[&](unsigned i,double&v){auto rc=F(integrator_init)(&in,dt,i%3,0,x(i));v=in.previous;return rc;}); \
    measure("integrator_reconfigure",#S,0,20000,[&](unsigned i,double&v){auto rc=F(integrator_reconfigure)(&in,dt,i%3);v=in.method;return rc;}); \
    require(F(integrator_reconfigure)(&in,dt,VCLP_FN_INTEGRATE_TRAPEZOID)); \
    measure("integrator_step",#S,0,20000,[&](unsigned i,double&v){auto rc=F(integrator_step)(&in,x(i),&out);v=out;return rc;}); \
    measure("diff_init",#S,0,20000,[&](unsigned i,double&v){auto rc=F(diff_init)(&d,dt,config(i),0,0);v=d.alpha;return rc;}); \
    measure("diff_reconfigure",#S,0,20000,[&](unsigned i,double&v){auto rc=F(diff_reconfigure)(&d,dt,config(i));v=d.alpha;return rc;}); \
    measure("diff_step",#S,0,20000,[&](unsigned i,double&v){auto rc=F(diff_step)(&d,x(i),&out);v=out;return rc;}); \
    measure("leaky_init",#S,0,10000,[&](unsigned i,double&v){auto rc=F(leaky_init)(&l,tau+x(i),dt,0);v=l.gain;return rc;}); \
    measure("leaky_reconfigure",#S,0,10000,[&](unsigned i,double&v){auto rc=F(leaky_reconfigure)(&l,tau+x(i),dt);v=l.gain;return rc;}); \
    measure("leaky_step",#S,0,20000,[&](unsigned i,double&v){auto rc=F(leaky_step)(&l,x(i),&out);v=out;return rc;}); \
    measure("sos_design",#S,1,10000,[&](unsigned i,double&v){auto rc=F(sos_design)(i%3,T(2000),T(100)+x(i),T(.707),&c);v=c.b0;return rc;}); \
    require(F(sos_design)(0,T(2000),T(100),T(.707),&c)); \
    measure("biquad_init",#S,1,20000,[&](unsigned i,double&v){auto rc=F(biquad_init)(&b,&c,x(i),0);v=b.z1;return rc;}); \
    measure("biquad_reconfigure",#S,1,20000,[&](unsigned,double&v){auto rc=F(biquad_reconfigure)(&b,&c);v=b.c.b0;return rc;}); \
    measure("biquad_step",#S,1,20000,[&](unsigned i,double&v){auto rc=F(biquad_step)(&b,x(i),&out);v=out;return rc;}); \
    for(unsigned count:{2u,8u,16u}) { \
        for(unsigned i=0;i<count;++i) cs[i]=c; \
        measure("cascade_init",#S,count,5000,[&](unsigned,double&v){auto rc=F(cascade_init)(&z,cs,count);v=z.count;return rc;}); \
        measure("cascade_reconfigure",#S,count,5000,[&](unsigned,double&v){auto rc=F(cascade_reconfigure)(&z,cs,count);v=z.section[count-1].c.b0;return rc;}); \
        measure("cascade_step",#S,count,10000,[&](unsigned i,double&v){auto rc=F(cascade_step)(&z,x(i),&out);v=out;return rc;}); \
    } \
    measure("butterworth_design",#S,16,5000,[&](unsigned i,double&v){auto rc=F(butterworth)(0,T(2000),T(100)+x(i),16,cs,16);v=cs[7].b0;return rc;}); \
    for(unsigned count:{16u,128u,1024u}) { \
        std::vector<T> co(count,T(1)/T(count)), w(2*count); \
        measure("fir_init",#S,count,2000,[&](unsigned i,double&v){auto rc=F(fir_init)(&fir,co.data(),count,w.data(),2*count,x(i));v=w[count];return rc;}); \
        measure("fir_reconfigure",#S,count,2000,[&](unsigned,double&v){auto rc=F(fir_reconfigure)(&fir,co.data(),count);v=w[0];return rc;}); \
        measure("fir_step",#S,count,2000,[&](unsigned i,double&v){auto rc=F(fir_step)(&fir,x(i),&out);v=out;return rc;}); \
    } \
}
// Macro parameter substitution must reach the inner symbol names.
#undef F
#undef TYPE
// Expand F/TYPE against the explicitly selected profile via per-profile definitions.
#define S f32
#define F(n) F1(n,S)
#define TYPE(n) CAT(F(n),_t)
BENCH(float,f32)
#undef S
#define S f64
BENCH(double,f64)
#undef S
}
#define SZ(n,s) sizeof(vclp_fn_##n##_##s##_t)
#define STATE(n) std::printf("\"" #n "\":{\"f32\":%zu,\"f64\":%zu}",SZ(n,f32),SZ(n,f64))
int main() {
    std::printf("{\n  \"clock\":\"std::chrono::steady_clock\",\n  \"batches\":%u,\n  \"warmup_batches\":1,\n  \"state_bytes\":{",batches);
    STATE(smooth); std::printf(","); STATE(highpass); std::printf(","); STATE(rate); std::printf(","); STATE(integrator); std::printf(","); STATE(diff); std::printf(","); STATE(leaky); std::printf(","); STATE(biquad); std::printf(","); STATE(cascade); std::printf(","); STATE(fir);
    std::printf("},\n  \"fir_workspace_max_bytes\":{\"f32\":%zu,\"f64\":%zu},\n  \"measurements\":[",size_t(2*VCLP_FN_FIR_MAX_TAPS)*sizeof(float),size_t(2*VCLP_FN_FIR_MAX_TAPS)*sizeof(double));
    bench_f32(); bench_f64(); std::printf("\n  ]\n}\n"); return 0;
}
