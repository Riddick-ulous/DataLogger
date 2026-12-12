#include "vclp/functions/functions.h"
#include <type_traits>
int main() {
    static_assert(std::is_standard_layout_v<vclp_fn_smooth_f32_t>);
    static_assert(std::is_standard_layout_v<vclp_fn_cascade_f64_t>);
    vclp_fn_smooth_f32_t s{}; float a=0, y=0;
    vclp_fn_sos_coeff_f64_t c{}; vclp_fn_biquad_f64_t b{}; double d=0;
    return !(vclp_fn_pt1_alpha_f32(0.02f,0.001f,&a)==VCLP_FN_OK &&
             vclp_fn_smooth_init_f32(&s,a,0)==VCLP_FN_OK &&
             vclp_fn_smooth_step_f32(&s,1,&y)==VCLP_FN_OK && y==a &&
             vclp_fn_sos_design_f64(VCLP_FN_FILTER_LOWPASS,1000,30,0.707,&c)==VCLP_FN_OK &&
             vclp_fn_biquad_init_f64(&b,&c,0,0)==VCLP_FN_OK &&
             vclp_fn_biquad_step_f64(&b,1,&d)==VCLP_FN_OK && d==c.b0);
}
