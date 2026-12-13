#include "vclp/functions/functions.h"
#include <type_traits>
int main() {
    static_assert(std::is_standard_layout_v<vclp_fn_eng_battery_t>);
    vclp_fn_eng_battery_t state{};
    double power=0;
    if(vclp_fn_eng_mech_power_f64(100,200,&power)!=VCLP_FN_OK || power!=20000) return 1;
    if(vclp_fn_eng_battery_init_f64(&state,360000,.5,20,400)!=VCLP_FN_OK) return 2;
    return vclp_fn_eng_battery_step_f64(&state,-20,400,1)==VCLP_FN_OK && state.soc==.5?0:3;
}
