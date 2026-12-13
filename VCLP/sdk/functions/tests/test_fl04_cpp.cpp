#include "vclp/functions/control.h"
#include <type_traits>
int main() {
    static_assert(std::is_standard_layout_v<vclp_fn_pid_f32_t>);
    static_assert(std::is_standard_layout_v<vclp_fn_pid_f64_t>);
    vclp_fn_pid_config_f64_t c{}; c.kp=2; c.dt=0.01; c.beta=1;
    c.u_min=-1;c.u_max=1;c.i_min=-2;c.i_max=2;
    vclp_fn_pid_prepared_f64_t p{};vclp_fn_pid_f64_t s{};
    vclp_fn_pid_input_f64_t in{};vclp_fn_pid_output_f64_t out{};in.setpoint=1;
    return !(vclp_fn_pid_prepare_f64(&c,&p)==0 && vclp_fn_pid_init_f64(&s,&p,0,0,0,0)==0 &&
             vclp_fn_pid_step_f64(&s,&in,&out)==0 && out.raw==2 && out.limited==1);
}
