#include "vclp/functions/conditioning.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
namespace {
constexpr unsigned batches=21,iterations=10000;
using clock_type=std::chrono::steady_clock;
volatile double sink=0;
bool first=true;
template<class Op> void bench(const char *profile,const char *op,Op call){
 std::array<double,batches> values{};
 for(unsigned i=0;i<1000;++i)call(i);
 for(unsigned j=0;j<batches;++j){auto a=clock_type::now();for(unsigned i=0;i<iterations;++i)call(i);auto b=clock_type::now();values[j]=std::chrono::duration<double,std::nano>(b-a).count()/iterations;}
 std::sort(values.begin(),values.end());std::printf("%s{\"profile\":\"%s\",\"operation\":\"%s\",\"median_ns\":%.9g,\"p95_ns\":%.9g,\"max_ns\":%.9g}",first?"":",",profile,op,values[batches/2],values[19],values.back());first=false;
}
void check(int rc){if(rc)std::abort();}
void run_f32(){
 float axes[64],values[4096];for(unsigned i=0;i<64;i++)axes[i]=(float)i;for(unsigned i=0;i<4096;i++)values[i]=(float)i;
 vclp_fn_lookup_f32_t t{64,64,axes,axes,values,VCLP_FN_CLAMP,VCLP_FN_CLAMP};float result=0;
 bench("f32","lookup64x64",[&](unsigned i){check(vclp_fn_lookup_eval_f32(&t,(float)(i%63),(float)12.5,&result));sink=result;});
 t.nx=2;t.ny=0;t.y=nullptr;t.py=VCLP_FN_REJECT;
 bench("f32","lookup2",[&](unsigned i){check(vclp_fn_lookup_eval_f32(&t,(float)(i%2),(float)0,&result));sink=result;});
 vclp_fn_fallback_config_f32_t cfg{};cfg.source[0]=1;cfg.source[1]=2;cfg.unit_id=9;cfg.recovery_samples=2;cfg.policy=VCLP_FN_FALLBACK_HOLD;cfg.max_age_ns=10;cfg.hold_age_ns=100;
 vclp_fn_fallback_f32_t s{};vclp_fn_selection_f32_t out{};vclp_fn_observation_f32_t a[5]{};vclp_fn_quality_clock_t c{};c.known=1;c.domain=1;c.epoch=1;
 for(unsigned i=0;i<5;i++){a[i].meta.received=1;a[i].meta.quality=1;a[i].meta.domain=1;a[i].meta.epoch=1;a[i].meta.source_id=i+1;a[i].meta.unit_id=9;a[i].value=(float)1;}
 bench("f32","fallback_init",[&](unsigned){check(vclp_fn_fallback_init_f32(&s,&cfg));sink=s.initialized;});
 bench("f32","fallback_step",[&](unsigned){++c.now_ns;for(unsigned i=0;i<2;i++){++a[i].meta.source_seq;a[i].meta.source_ns=c.now_ns;}check(vclp_fn_fallback_step_f32(&s,&a[0],&a[1],&c,1,&out));sink=out.selected.value;});
 vclp_fn_monitor_config_f32_t mc{};mc.trip_lo=-2;mc.trip_hi=2;mc.recover_lo=-1;mc.recover_hi=1;mc.max_rate=(float)1e9;mc.min_dt_ns=1;mc.max_age_ns=10;mc.bad_samples=2;mc.good_samples=2;mc.source_id=1;mc.unit_id=9;
 vclp_fn_monitor_f32_t ms{};vclp_fn_monitor_result_f32_t mo{};check(vclp_fn_monitor_init_f32(&ms,&mc));
 bench("f32","monitor_step",[&](unsigned){++c.now_ns;++a[0].meta.source_seq;a[0].meta.source_ns=c.now_ns;check(vclp_fn_monitor_step_f32(&ms,&a[0],&c,1,&mo));sink=mo.valid;});
 vclp_fn_vote_f32_t vo{};for(unsigned i=0;i<5;i++)a[i].meta.source_ns=c.now_ns;
 bench("f32","vote5",[&](unsigned){check(vclp_fn_vote_f32(a,5,&c,9,10,0,0,(float)0,&vo));sink=vo.selected.value;});
 std::printf(",\n{\"profile\":\"%s\",\"operation\":\"sizes\",\"observation_bytes\":%zu,\"fallback_bytes\":%zu,\"monitor_bytes\":%zu,\"selection_bytes\":%zu,\"lookup_bytes\":%zu}","f32",sizeof(vclp_fn_observation_f32_t),sizeof(vclp_fn_fallback_f32_t),sizeof(vclp_fn_monitor_f32_t),sizeof(vclp_fn_selection_f32_t),sizeof(vclp_fn_lookup_f32_t));
}
void run_f64(){
 double axes[64],values[4096];for(unsigned i=0;i<64;i++)axes[i]=(double)i;for(unsigned i=0;i<4096;i++)values[i]=(double)i;
 vclp_fn_lookup_f64_t t{64,64,axes,axes,values,VCLP_FN_CLAMP,VCLP_FN_CLAMP};double result=0;
 bench("f64","lookup64x64",[&](unsigned i){check(vclp_fn_lookup_eval_f64(&t,(double)(i%63),(double)12.5,&result));sink=result;});
 t.nx=2;t.ny=0;t.y=nullptr;t.py=VCLP_FN_REJECT;
 bench("f64","lookup2",[&](unsigned i){check(vclp_fn_lookup_eval_f64(&t,(double)(i%2),(double)0,&result));sink=result;});
 vclp_fn_fallback_config_f64_t cfg{};cfg.source[0]=1;cfg.source[1]=2;cfg.unit_id=9;cfg.recovery_samples=2;cfg.policy=VCLP_FN_FALLBACK_HOLD;cfg.max_age_ns=10;cfg.hold_age_ns=100;
 vclp_fn_fallback_f64_t s{};vclp_fn_selection_f64_t out{};vclp_fn_observation_f64_t a[5]{};vclp_fn_quality_clock_t c{};c.known=1;c.domain=1;c.epoch=1;
 for(unsigned i=0;i<5;i++){a[i].meta.received=1;a[i].meta.quality=1;a[i].meta.domain=1;a[i].meta.epoch=1;a[i].meta.source_id=i+1;a[i].meta.unit_id=9;a[i].value=(double)1;}
 bench("f64","fallback_init",[&](unsigned){check(vclp_fn_fallback_init_f64(&s,&cfg));sink=s.initialized;});
 bench("f64","fallback_step",[&](unsigned){++c.now_ns;for(unsigned i=0;i<2;i++){++a[i].meta.source_seq;a[i].meta.source_ns=c.now_ns;}check(vclp_fn_fallback_step_f64(&s,&a[0],&a[1],&c,1,&out));sink=out.selected.value;});
 vclp_fn_monitor_config_f64_t mc{};mc.trip_lo=-2;mc.trip_hi=2;mc.recover_lo=-1;mc.recover_hi=1;mc.max_rate=(double)1e9;mc.min_dt_ns=1;mc.max_age_ns=10;mc.bad_samples=2;mc.good_samples=2;mc.source_id=1;mc.unit_id=9;
 vclp_fn_monitor_f64_t ms{};vclp_fn_monitor_result_f64_t mo{};check(vclp_fn_monitor_init_f64(&ms,&mc));
 bench("f64","monitor_step",[&](unsigned){++c.now_ns;++a[0].meta.source_seq;a[0].meta.source_ns=c.now_ns;check(vclp_fn_monitor_step_f64(&ms,&a[0],&c,1,&mo));sink=mo.valid;});
 vclp_fn_vote_f64_t vo{};for(unsigned i=0;i<5;i++)a[i].meta.source_ns=c.now_ns;
 bench("f64","vote5",[&](unsigned){check(vclp_fn_vote_f64(a,5,&c,9,10,0,0,(double)0,&vo));sink=vo.selected.value;});
 std::printf(",\n{\"profile\":\"%s\",\"operation\":\"sizes\",\"observation_bytes\":%zu,\"fallback_bytes\":%zu,\"monitor_bytes\":%zu,\"selection_bytes\":%zu,\"lookup_bytes\":%zu}","f64",sizeof(vclp_fn_observation_f64_t),sizeof(vclp_fn_fallback_f64_t),sizeof(vclp_fn_monitor_f64_t),sizeof(vclp_fn_selection_f64_t),sizeof(vclp_fn_lookup_f64_t));
}
}
int main(){std::printf("{\"batches\":%u,\"iterations\":%u,\"measurements\":[",batches,iterations);run_f32();run_f64();std::puts("]}");}
