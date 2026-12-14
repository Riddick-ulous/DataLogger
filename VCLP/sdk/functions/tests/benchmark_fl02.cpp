#include "vclp/functions/functions.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <vector>
namespace {
constexpr unsigned batches=21, iterations=20000;
using Clock=std::chrono::steady_clock;
volatile double sink=0;
bool first=true;
void require(vclp_fn_status_t rc) { if(rc!=VCLP_FN_OK) { std::fprintf(stderr,"status %d\n",int(rc)); std::exit(1); } }
template<class Call> void measure(const char *name, const char *profile, unsigned cap, Call call) {
    std::array<double,batches> sample{};
    for(unsigned b=0;b<=batches;++b) {
        double sum=0; int32_t rc=0;
        auto start=Clock::now();
        for(unsigned i=0;i<iterations;++i) { double v=0; rc|=call(i,v); sum+=v; }
        auto end=Clock::now(); sink=sum; require(rc);
        if(b) sample[b-1]=std::chrono::duration<double,std::nano>(end-start).count()/iterations;
    }
    std::sort(sample.begin(),sample.end());
    std::printf("%s\n    {\"function\":\"%s\",\"profile\":\"%s\",\"capacity\":%u,\"median_ns_per_call\":%.6f,\"p95_ns_per_call\":%.6f,\"p99_ns_per_call\":%.6f,\"max_batch_mean_ns_per_call\":%.6f}",first?"":",",name,profile,cap,sample[10],sample[19],sample[20],sample[20]);
    first=false;
}
double input(unsigned i) { return (i%2u?1.0:-1.0)*(1.0+i%127u)*(i%4u==0?1e-6:1.0); }
#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define BENCH(T,S) \
void CAT(bench_,S)() { \
    vclp_fn_running_t running{}; vclp_fn_running_result_t r{}; \
    require(vclp_fn_running_init(&running)); \
    for(unsigned i=0;i<512;++i) require(CAT(vclp_fn_running_step_,S)(&running,T(input(i)))); \
    measure("running_step",#S,0,[&](unsigned i,double& v){auto rc=CAT(vclp_fn_running_step_,S)(&running,T(input(i)));v=running.count;return rc;}); \
    measure("running_get",#S,0,[&](unsigned,double& v){auto rc=vclp_fn_running_get(&running,&r);v=r.mean+r.rms+r.variance;return rc;}); \
    vclp_fn_peak_t peak{}; vclp_fn_peak_result_t pr{}; require(vclp_fn_peak_init(&peak,4)); \
    measure("peak_step",#S,0,[&](unsigned i,double& v){auto rc=CAT(vclp_fn_peak_step_,S)(&peak,T(input(i)),&pr);v=pr.value;return rc;}); \
    for(unsigned cap: {1u,16u,257u,65536u}) { \
        std::vector<T> buffer(cap); \
        std::vector<CAT(CAT(vclp_fn_minmax_node_,S),_t)> tree(vclp_fn_minmax_workspace_count(cap)); \
        CAT(CAT(vclp_fn_moving_,S),_t) moving{}; CAT(CAT(vclp_fn_minmax_,S),_t) mm{}; \
        vclp_fn_moving_result_t mv{}; vclp_fn_minmax_result_t mr{}; \
        require(CAT(vclp_fn_moving_init_,S)(&moving,buffer.data(),buffer.size(),cap,128)); \
        require(CAT(vclp_fn_minmax_init_,S)(&mm,tree.data(),tree.size(),cap)); \
        for(unsigned i=0;i<cap;++i){require(CAT(vclp_fn_moving_step_,S)(&moving,T(input(i))));require(CAT(vclp_fn_minmax_step_,S)(&mm,T(input(i))));} \
        measure("moving_step",#S,cap,[&](unsigned i,double& v){auto rc=CAT(vclp_fn_moving_step_,S)(&moving,T(input(i)));v=moving.head;return rc;}); \
        measure("moving_get",#S,cap,[&](unsigned,double& v){auto rc=CAT(vclp_fn_moving_get_,S)(&moving,&mv);v=mv.mean+mv.rms;return rc;}); \
        measure("minmax_step",#S,cap,[&](unsigned i,double& v){auto rc=CAT(vclp_fn_minmax_step_,S)(&mm,T(input(i)));v=mm.head;return rc;}); \
        measure("minmax_get",#S,cap,[&](unsigned,double& v){auto rc=CAT(vclp_fn_minmax_get_,S)(&mm,&mr);v=mr.minimum+mr.maximum;return rc;}); \
    } \
}
BENCH(float,f32)
BENCH(double,f64)
}
int main() {
    std::printf("{\n  \"clock\":\"std::chrono::steady_clock\",\n  \"batches\":%u,\n  \"calls_per_batch\":%u,\n  \"warmup_batches\":1,\n  \"state_bytes\":{\"running\":%zu,\"moving_f32\":%zu,\"moving_f64\":%zu,\"minmax_f32\":%zu,\"minmax_f64\":%zu,\"edge\":%zu,\"debounce\":%zu,\"peak\":%zu},\n  \"workspace_max_bytes\":{\"moving_f32\":%zu,\"moving_f64\":%zu,\"minmax_f32\":%zu,\"minmax_f64\":%zu},\n  \"measurements\":[",batches,iterations,sizeof(vclp_fn_running_t),sizeof(vclp_fn_moving_f32_t),sizeof(vclp_fn_moving_f64_t),sizeof(vclp_fn_minmax_f32_t),sizeof(vclp_fn_minmax_f64_t),sizeof(vclp_fn_edge_t),sizeof(vclp_fn_debounce_t),sizeof(vclp_fn_peak_t),size_t(VCLP_FN_MAX_WINDOW)*sizeof(float),size_t(VCLP_FN_MAX_WINDOW)*sizeof(double),vclp_fn_minmax_workspace_count(VCLP_FN_MAX_WINDOW)*sizeof(vclp_fn_minmax_node_f32_t),vclp_fn_minmax_workspace_count(VCLP_FN_MAX_WINDOW)*sizeof(vclp_fn_minmax_node_f64_t));
    bench_f32(); bench_f64();
    vclp_fn_edge_t edge{}; vclp_fn_debounce_t debounce{}; vclp_fn_edge_result_t result{};
    require(vclp_fn_edge_init(&edge,0)); require(vclp_fn_debounce_init(&debounce,0,3,2));
    measure("edge_step","discrete",0,[&](unsigned i,double& v){auto rc=vclp_fn_edge_step(&edge,i%2,&result);v=result.value;return rc;});
    measure("debounce_step","discrete",0,[&](unsigned i,double& v){auto rc=vclp_fn_debounce_step(&debounce,(i/4)%2,&result);v=result.value;return rc;});
    std::printf("\n  ]\n}\n"); return 0;
}
