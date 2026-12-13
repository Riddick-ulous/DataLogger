#include "vclp/functions/estimation.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <vector>
namespace {
constexpr unsigned batches=21, calls=1024;
using Clock=std::chrono::steady_clock;
volatile double sink=0;
bool first=true;
void require(int32_t rc){if(rc!=VCLP_FN_OK){std::fprintf(stderr,"FL05 benchmark status %d\n",int(rc));std::exit(1);}}
template<class State,class Call> void measure(const char *op,const char *profile,unsigned n,unsigned m,const State& base,Call call){
    std::array<double,batches> sample{};
    std::vector<State> instances(calls);
    for(unsigned b=0;b<=batches;++b){
        std::fill(instances.begin(),instances.end(),base);
        double sum=0;int32_t rc=0;auto begin=Clock::now();
        for(unsigned i=0;i<calls;++i){rc|=call(instances[i]);sum+=instances[i].x[0];}
        auto end=Clock::now();sink=sum;require(rc);
        if(b)sample[b-1]=std::chrono::duration<double,std::nano>(end-begin).count()/calls;
    }
    std::sort(sample.begin(),sample.end());
    std::printf("%s\n{\"operation\":\"%s\",\"profile\":\"%s\",\"n\":%u,\"m\":%u,\"median_ns_per_call\":%.6f,\"p95_ns_per_call\":%.6f,\"max_batch_mean_ns_per_call\":%.6f}",first?"":",",op,profile,n,m,sample[10],sample[19],sample[20]);first=false;
}
#define CAT0(a,b) a##b
#define CAT(a,b) CAT0(a,b)
#define API(a) CAT(vclp_fn_##a##_,S)
#define TYPE(a) CAT(API(a),_t)
#define BENCH(T) \
void CAT(bench_,S)(const char* profile){ \
    for(auto d: {std::array<unsigned,2>{1,1},{2,1},{2,2},{4,2},{4,4},{8,1},{8,4}}){ \
        unsigned n=d[0],m=d[1];TYPE(kf) base{};TYPE(kf_workspace) w{};vclp_fn_kf_scratch_t sc{}; \
        T x[8]{},p[64]{},f[64]{},q[64]{},h[32]{},r[16]{},z[4]{}; \
        for(unsigned i=0;i<n;++i){x[i]=T(.1*(i+1));p[i*n+i]=T(1);f[i*n+i]=T(.99);q[i*n+i]=T(.001);if(i+1<n)f[i*n+i+1]=T(.005);} \
        for(unsigned i=0;i<m;++i){h[i*n+i]=T(1);z[i]=T(.2);for(unsigned j=0;j<m;++j)r[i*m+j]=i==j?T(.1):T(.01);} \
        require(API(kf_init)(&base,n,0,x,p)); \
        measure("init",profile,n,m,base,[&](auto& s){return API(kf_init)(&s,n,0,x,p);}); \
        measure("predict",profile,n,m,base,[&](auto& s){return API(kf_predict)(&s,1,f,q,nullptr,&sc);}); \
        require(API(kf_predict)(&base,1,f,q,nullptr,&sc)); \
        measure("correct",profile,n,m,base,[&](auto& s){return API(kf_correct)(&s,1,m,h,r,z,nullptr,0,&w,&sc);}); \
    } \
}
#define S f32
BENCH(float)
#undef S
#define S f64
BENCH(double)
#undef S
}
int main(){
    std::printf("{\"clock\":\"std::chrono::steady_clock\",\"batches\":%u,\"warmup_batches\":1,\"calls_per_batch\":%u,\"state_bytes\":{\"f32\":%zu,\"f64\":%zu},\"diagnostics_bytes\":{\"f32\":%zu,\"f64\":%zu},\"alpha_beta_state_bytes\":{\"f32\":%zu,\"f64\":%zu},\"scratch_bytes\":%zu,\"measurements\":[",batches,calls,sizeof(vclp_fn_kf_f32_t),sizeof(vclp_fn_kf_f64_t),sizeof(vclp_fn_kf_workspace_f32_t),sizeof(vclp_fn_kf_workspace_f64_t),sizeof(vclp_fn_ab_f32_t),sizeof(vclp_fn_ab_f64_t),sizeof(vclp_fn_kf_scratch_t));
    bench_f32("f32");bench_f64("f64");std::puts("\n]}");return 0;
}
