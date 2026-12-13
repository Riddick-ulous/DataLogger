#include "vclp/functions/engineering.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdlib>
#include <cstdio>
#include <cmath>
using clock_type=std::chrono::steady_clock;
static void check(vclp_fn_status_t rc) { if(rc!=VCLP_FN_OK) std::abort(); }
static bool first=true;
template<class F> void measure(const char *op,const char *profile,F call) {
    constexpr int n=20000, blocks=21;
    for(int i=0;i<1000;i++) call(i);
    std::array<double,blocks> a{};
    for(auto &t:a) { auto begin=clock_type::now(); for(int i=0;i<n;i++) call(i); t=std::chrono::duration<double,std::nano>(clock_type::now()-begin).count()/n; }
    std::sort(a.begin(),a.end());
    std::printf("%s{\"operation\":\"%s\",\"profile\":\"%s\",\"median_ns\":%.9g,\"p95_ns\":%.9g,\"max_ns\":%.9g}",first?"":",",op,profile,a[blocks/2],a[19],a[20]);first=false;
}
#define RUN(T,S) do { \
    T out=0; vclp_fn_eng_pose_##S##_t pose{}; vclp_fn_eng_battery_limits_##S##_t lim{}; vclp_fn_eng_integral_t integral{}; vclp_fn_eng_battery_t battery{}; \
    check(vclp_fn_eng_integral_init_##S(&integral,1));check(vclp_fn_eng_battery_init_##S(&battery,1e9,.5,1,400)); \
    measure("slip_ratio",#S,[&](int i){check(vclp_fn_eng_slip_ratio_##S(20,T(20+(i%13)*.1),1,&out));}); \
    measure("bicycle_step",#S,[&](int i){check(vclp_fn_eng_bicycle_step_##S(1,2,T((i%13)*.1),20,2.7,.1,.001,&pose));}); \
    measure("mech_power",#S,[&](int i){check(vclp_fn_eng_mech_power_##S(T(i%400),200,&out));}); \
    measure("integral_init",#S,[&](int i){check(vclp_fn_eng_integral_init_##S(&integral,T(i%3)));}); \
    measure("integral_step",#S,[&](int i){check(vclp_fn_eng_integral_step_##S(&integral,T(i%2?-1:1),.01));}); \
    measure("battery_init",#S,[&](int i){check(vclp_fn_eng_battery_init_##S(&battery,1e9,.5,T(i%3),400));}); \
    measure("battery_step",#S,[&](int i){check(vclp_fn_eng_battery_step_##S(&battery,T(i%2?-1:1),400,.01));}); \
    measure("thermal_rc",#S,[&](int i){check(vclp_fn_eng_thermal_rc_##S(T(300+(i%13)),300,200,.5,1000,.01,&out));}); \
    measure("battery_limits",#S,[&](int i){check(vclp_fn_eng_battery_limits_##S(T(350+(i%13)),.1,300,450,500,500,&lim));}); \
    if(!std::isfinite(out)||!std::isfinite(pose.yaw)||!std::isfinite(lim.charge_power))std::abort(); \
} while(0)
int main() {
    std::printf("{\"blocks\":21,\"calls_per_block\":20000,\"state_bytes\":{\"integral\":%zu,\"battery\":%zu},\"measurements\":[",sizeof(vclp_fn_eng_integral_t),sizeof(vclp_fn_eng_battery_t));
    RUN(float,f32);RUN(double,f64);
    std::puts("]}");
}
