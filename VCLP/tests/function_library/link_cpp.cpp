#include "vclp/functions/functions.h"
int main() {
    vclp_fn_eng_battery_t battery{};
    double power{};
    if (vclp_fn_eng_mech_power_f64(100., 200., &power) != VCLP_FN_OK || power != 20000.) return 1;
    if (vclp_fn_eng_battery_init_f64(&battery, 360000., .5, 20., 400.) != VCLP_FN_OK) return 2;
    return vclp_fn_eng_battery_step_f64(&battery, -20., 400., 1.) == VCLP_FN_OK && battery.soc == .5 ? 0 : 3;
}
