#include "vclp/functions/functions.h"
#include <array>
#include <type_traits>
int main() {
    static_assert(std::is_standard_layout_v<vclp_fn_running_t>);
    static_assert(std::is_standard_layout_v<vclp_fn_moving_f32_t>);
    static_assert(std::is_standard_layout_v<vclp_fn_minmax_f64_t>);
    std::array<float,3> samples{};
    vclp_fn_moving_f32_t s{}; vclp_fn_moving_result_t r{};
    vclp_fn_edge_t edge{}; vclp_fn_edge_result_t e{};
    return !(vclp_fn_moving_init_f32(&s,samples.data(),samples.size(),3,16)==VCLP_FN_OK &&
             vclp_fn_moving_step_f32(&s,4)==VCLP_FN_OK &&
             vclp_fn_moving_get_f32(&s,&r)==VCLP_FN_OK && r.mean==4 && r.rms==4 &&
             vclp_fn_edge_init(&edge,0)==VCLP_FN_OK &&
             vclp_fn_edge_step(&edge,1,&e)==VCLP_FN_OK && e.rising==1);
}
