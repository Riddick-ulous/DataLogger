#include "vclp/functions/conditioning.h"
#include <type_traits>
int main(){
 static_assert(std::is_standard_layout_v<vclp_fn_observation_f32_t>);
 static_assert(std::is_standard_layout_v<vclp_fn_fallback_f64_t>);
 vclp_fn_observation_f32_t a{};vclp_fn_quality_clock_t c{};vclp_fn_quality_view_t v{};
 return vclp_fn_observation_assess_f32(&a,&c,1,1,0,&v)!=VCLP_FN_OK||v.usable;
}
