#include "vclp/functions/functions.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstdint>

namespace {
constexpr unsigned batches=41, iterations=20000;
using Clock=std::chrono::steady_clock;
volatile double sink=0;
bool first=true;
template<class Call> void measure(const char* name, Call call) {
    std::array<double,batches> sample{};
    for(unsigned b=0;b<=batches;++b) {
        double sum=0;
        int32_t rc=0;
        const auto start=Clock::now();
        for(unsigned i=0;i<iterations;++i) {
            double value=0;
            rc |= call(i,value);
            sum+=value;
        }
        const auto end=Clock::now();
        sink=sum;
        if(rc!=0) { std::fprintf(stderr,"benchmark %s failed: %d\n",name,rc); std::exit(1); }
        if(b) sample[b-1]=std::chrono::duration<double,std::nano>(end-start).count()/iterations;
    }
    std::sort(sample.begin(),sample.end());
    std::printf("%s\n    {\"function\":\"%s\",\"median_ns_per_call\":%.6f,\"p95_ns_per_call\":%.6f,\"p99_ns_per_call\":%.6f,\"max_batch_mean_ns_per_call\":%.6f}",first?"":",",name,sample[20],sample[38],sample[40],sample[40]);
    first=false;
}
#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define BENCH(T,S) \
void CAT(bench_,S)() { \
  CAT(CAT(vclp_fn_hysteresis_,S),_t) state{}; \
  uint32_t bit=0; \
  if(CAT(vclp_fn_hysteresis_init_,S)(&state,T(0.25),T(0.75),0)!=VCLP_FN_OK) std::exit(1); \
  measure("clamp_" #S,[](unsigned i,double& v){T o=0; auto rc=CAT(vclp_fn_clamp_,S)(T(i%128)/64-1,T(-0.5),T(0.5),&o);v=o;return rc;}); \
  measure("lerp_" #S,[](unsigned i,double& v){T o=0; auto rc=CAT(vclp_fn_lerp_,S)(T(-40),T(120),T(i%128)/128,&o);v=o;return rc;}); \
  measure("bilerp_" #S,[](unsigned i,double& v){T o=0; auto rc=CAT(vclp_fn_bilerp_,S)(T(-40),T(20),T(50),T(120),T(i%128)/128,T(i%64)/64,&o);v=o;return rc;}); \
  measure("normalize_" #S,[](unsigned i,double& v){T o=0; auto rc=CAT(vclp_fn_normalize_,S)(T(i%128),T(0),T(127),VCLP_FN_CLAMP,&o);v=o;return rc;}); \
  measure("map_" #S,[](unsigned i,double& v){T o=0; auto rc=CAT(vclp_fn_map_,S)(T(i%128),T(0),T(127),T(-40),T(120),VCLP_FN_CLAMP,&o);v=o;return rc;}); \
  measure("deadband_" #S,[](unsigned i,double& v){T o=0; auto rc=CAT(vclp_fn_deadband_,S)(T(i%128)/64-1,T(0.2),&o);v=o;return rc;}); \
  measure("safe_div_" #S,[](unsigned i,double& v){T o=0; auto rc=CAT(vclp_fn_safe_div_,S)(T(i%128),T(3.2),T(0.1),&o);v=o;return rc;}); \
  measure("wrap_rad_" #S,[](unsigned i,double& v){T o=0; auto rc=CAT(vclp_fn_wrap_rad_,S)(T(i%128)/4-16,&o);v=o;return rc;}); \
  measure("wrap_deg_" #S,[](unsigned i,double& v){T o=0; auto rc=CAT(vclp_fn_wrap_deg_,S)(T(i%128)*10-640,&o);v=o;return rc;}); \
  measure("gain_offset_" #S,[](unsigned i,double& v){T o=0; auto rc=CAT(vclp_fn_gain_offset_,S)(T(i%128),T(1.05),T(-0.5),&o);v=o;return rc;}); \
  measure("hysteresis_init_" #S,[&](unsigned i,double& v){auto rc=CAT(vclp_fn_hysteresis_init_,S)(&state,T(0.25),T(0.75),i%2);v=state.value;return rc;}); \
  measure("hysteresis_reset_" #S,[&](unsigned i,double& v){auto rc=CAT(vclp_fn_hysteresis_reset_,S)(&state,i%2);v=state.value;return rc;}); \
  measure("hysteresis_step_" #S,[&](unsigned i,double& v){auto rc=CAT(vclp_fn_hysteresis_step_,S)(&state,T(i%128)/128,&bit);v=bit;return rc;}); \
}
BENCH(float,f32)
BENCH(double,f64)
}
int main() {
    std::printf("{\n  \"clock\":\"std::chrono::steady_clock\",\n  \"batches\":%u,\n  \"calls_per_batch\":%u,\n  \"warmup_batches\":1,\n  \"state_bytes\":{\"hysteresis_f32\":%zu,\"hysteresis_f64\":%zu},\n  \"state_alignment_bytes\":{\"hysteresis_f32\":%zu,\"hysteresis_f64\":%zu},\n  \"measurements\":[",batches,iterations,sizeof(vclp_fn_hysteresis_f32_t),sizeof(vclp_fn_hysteresis_f64_t),alignof(vclp_fn_hysteresis_f32_t),alignof(vclp_fn_hysteresis_f64_t));
    bench_f32(); bench_f64();
    std::printf("\n  ]\n}\n");
    return 0;
}
