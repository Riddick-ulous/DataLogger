#ifndef VCLP_FUNCTIONS_ENGINEERING_H
#define VCLP_FUNCTIONS_ENGINEERING_H
#include "vclp/functions/types.h"
#ifdef __cplusplus
extern "C" {
#endif
/* All inputs use SI units except explicit unit conversions. See FL06.md. */
enum { VCLP_FN_ENG_MOTORING=0, VCLP_FN_ENG_GENERATING=1 };
enum { VCLP_FN_ENG_TO_SI=0, VCLP_FN_ENG_FROM_SI=1 };
enum { VCLP_FN_ENG_RPM=0, VCLP_FN_ENG_KMH, VCLP_FN_ENG_DEG,
       VCLP_FN_ENG_BAR, VCLP_FN_ENG_AH, VCLP_FN_ENG_WH,
       VCLP_FN_ENG_CELSIUS, VCLP_FN_ENG_PERCENT };
/* Positive/negative integrals are nonnegative magnitudes in SI units.
 * Accumulator storage is Binary64 even for F32 inputs. */
typedef struct { double positive,negative,positive_comp,negative_comp,previous; uint32_t initialized; } vclp_fn_eng_integral_t;
typedef struct { vclp_fn_eng_integral_t charge,energy; double capacity_c,soc_initial,soc,net_charge,net_comp; uint32_t initialized; } vclp_fn_eng_battery_t;
#define VCLP_ENG_API(T,S) \
typedef struct { T x,y; } vclp_fn_eng_vec2_##S##_t; \
typedef struct { T x,y,yaw; } vclp_fn_eng_pose_##S##_t; \
typedef struct { T omega,torque; } vclp_fn_eng_shaft_##S##_t; \
typedef struct { T discharge_current,charge_current,discharge_power,charge_power; } vclp_fn_eng_battery_limits_##S##_t; \
typedef struct { T magnitude; uint32_t plausible; } vclp_fn_eng_plausibility_##S##_t; \
vclp_fn_status_t vclp_fn_eng_slip_ratio_##S(T vx,T wheel_v,T min_speed,T *out); \
vclp_fn_status_t vclp_fn_eng_slip_angle_##S(T vx,T vy,T min_speed,T *out); \
vclp_fn_status_t vclp_fn_eng_wheel_speed_##S(T omega,T radius,T *out); \
vclp_fn_status_t vclp_fn_eng_wheel_omega_##S(T speed,T radius,T *out); \
vclp_fn_status_t vclp_fn_eng_rolling_radius_##S(T speed,T omega,T min_omega,T *out); \
vclp_fn_status_t vclp_fn_eng_rotate2_##S(T x,T y,T yaw,uint32_t inverse,vclp_fn_eng_vec2_##S##_t *out); \
vclp_fn_status_t vclp_fn_eng_wheel_frame_##S(T vx,T vy,T yaw_rate,T wheel_x,T wheel_y,T steer,vclp_fn_eng_vec2_##S##_t *out); \
vclp_fn_status_t vclp_fn_eng_yaw_rate_##S(T speed,T wheelbase,T steer,T *out); \
vclp_fn_status_t vclp_fn_eng_bicycle_step_##S(T x,T y,T yaw,T speed,T wheelbase,T steer,T dt,vclp_fn_eng_pose_##S##_t *out); \
vclp_fn_status_t vclp_fn_eng_mech_power_##S(T torque,T omega,T *out); \
vclp_fn_status_t vclp_fn_eng_torque_from_power_##S(T power,T omega,T min_omega,T *out); \
vclp_fn_status_t vclp_fn_eng_omega_from_power_##S(T power,T torque,T min_torque,T *out); \
vclp_fn_status_t vclp_fn_eng_gear_ratio_##S(T input_omega,T output_omega,T min_omega,T *out); \
vclp_fn_status_t vclp_fn_eng_electrical_power_##S(T voltage,T current,T *out); \
vclp_fn_status_t vclp_fn_eng_efficiency_power_##S(T power,T eta_motor,T eta_regen,T *out); \
vclp_fn_status_t vclp_fn_eng_dc_power_##S(T shaft_power,T eta_motor,T eta_regen,T *out); \
vclp_fn_status_t vclp_fn_eng_efficiency_ratio_##S(T dc_power,T shaft_power,T min_input_power,T *out); \
vclp_fn_status_t vclp_fn_eng_gear_##S(T omega,T torque,T ratio,T eta_motor,T eta_regen,uint32_t flow,vclp_fn_eng_shaft_##S##_t *out); \
vclp_fn_status_t vclp_fn_eng_resistance_##S(T delta_v,T delta_i,T min_delta_i,T *out); \
vclp_fn_status_t vclp_fn_eng_integral_init_##S(vclp_fn_eng_integral_t *s,T previous); \
vclp_fn_status_t vclp_fn_eng_integral_step_##S(vclp_fn_eng_integral_t *s,T current,T dt); \
vclp_fn_status_t vclp_fn_eng_battery_init_##S(vclp_fn_eng_battery_t *s,T capacity_c,T soc,T current,T voltage); \
vclp_fn_status_t vclp_fn_eng_battery_step_##S(vclp_fn_eng_battery_t *s,T current,T voltage,T dt); \
vclp_fn_status_t vclp_fn_eng_heat_capacity_##S(T mass,T specific_heat,T *out); \
vclp_fn_status_t vclp_fn_eng_heat_balance_##S(T temperature,T ambient,T resistance,T heat_input,T *out); \
vclp_fn_status_t vclp_fn_eng_thermal_mass_##S(T temperature,T heat_input,T heat_capacity,T dt,T *out); \
vclp_fn_status_t vclp_fn_eng_thermal_rc_##S(T temperature,T ambient,T heat_input,T resistance,T heat_capacity,T dt,T *out); \
vclp_fn_status_t vclp_fn_eng_derating_##S(T temperature,T start,T stop,T *out); \
vclp_fn_status_t vclp_fn_eng_brake_force_##S(T pressure,T effective_clamp_area,T *out); \
vclp_fn_status_t vclp_fn_eng_brake_torque_##S(T normal_force,T friction,T effective_radius,T *out); \
vclp_fn_status_t vclp_fn_eng_brake_power_##S(T torque,T omega,T *out); \
vclp_fn_status_t vclp_fn_eng_brake_energy_step_##S(vclp_fn_eng_integral_t *s,T torque,T omega,T dt); \
vclp_fn_status_t vclp_fn_eng_range_##S(T value,T lo,T hi,uint32_t *out); \
vclp_fn_status_t vclp_fn_eng_rate_##S(T value,T previous,T dt,T max_rate,vclp_fn_eng_plausibility_##S##_t *out); \
vclp_fn_status_t vclp_fn_eng_deviation_##S(T a,T b,T max_deviation,vclp_fn_eng_plausibility_##S##_t *out); \
vclp_fn_status_t vclp_fn_eng_convert_##S(T value,uint32_t unit,uint32_t direction,T *out); \
vclp_fn_status_t vclp_fn_eng_long_transfer_##S(T mass,T ax,T cg_height,T wheelbase,T *out); \
vclp_fn_status_t vclp_fn_eng_lat_transfer_##S(T effective_mass,T ay,T effective_height,T track,T *out); \
vclp_fn_status_t vclp_fn_eng_friction_ellipse_##S(T fx,T fy,T fx_limit,T fy_limit,T *out); \
vclp_fn_status_t vclp_fn_eng_friction_circle_##S(T fx,T fy,T normal_load,T mu,T *out); \
vclp_fn_status_t vclp_fn_eng_battery_limits_##S(T voc,T resistance,T vmin,T vmax,T discharge_current,T charge_current,vclp_fn_eng_battery_limits_##S##_t *out); \
vclp_fn_status_t vclp_fn_eng_torque_limit_##S(T omega,T torque_limit,T power_limit,uint32_t flow,T *out);
VCLP_ENG_API(float,f32)
VCLP_ENG_API(double,f64)
#undef VCLP_ENG_API
#ifdef __cplusplus
}
#endif
#endif
