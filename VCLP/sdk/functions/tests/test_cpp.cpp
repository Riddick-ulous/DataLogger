#include "vclp/functions/functions.h"
#include <type_traits>
int main() {
    static_assert(std::is_standard_layout_v<vclp_fn_hysteresis_f32_t>);
    static_assert(std::is_standard_layout_v<vclp_fn_hysteresis_f64_t>);
    float a=0; double b=0; vclp_fn_hysteresis_f64_t state{}; uint32_t out=0;
    return !(vclp_fn_lerp_f32(0,4,0.5f,&a)==VCLP_FN_OK && a==2 &&
             vclp_fn_map_f64(0.5,0,1,0,8,VCLP_FN_REJECT,&b)==VCLP_FN_OK && b==4 &&
             vclp_fn_hysteresis_init_f64(&state,0,1,0)==VCLP_FN_OK &&
             vclp_fn_hysteresis_step_f64(&state,1,&out)==VCLP_FN_OK && out==1);
}
