#define E_CAT_(a,b) a##b
#define E_CAT(a,b) E_CAT_(a,b)
#define E_FN(n) E_CAT(vclp_fn_eng_##n##_,S)
#define E_TYPE(n) E_CAT(E_CAT(vclp_fn_eng_##n##_,S),_t)
#define E_LOCAL(n) E_CAT(eng_##n##_,S)
#define E_CHECK(out,...) do { const double inputs[]={__VA_ARGS__}; vclp_fn_status_t st=eng_check(out,inputs,sizeof(inputs)/sizeof(inputs[0])); if(st!=VCLP_FN_OK) return st; } while(0)
#define E_DOMAIN(condition) do { if(!(condition)) return VCLP_FN_DOMAIN; } while(0)
static int E_LOCAL(fits)(double x) { return isfinite(x)&&fabs(x)<=(double)MAX_VALUE; }
static vclp_fn_status_t E_LOCAL(put)(double x,T *out)
{
    if (!E_LOCAL(fits)(x)) return VCLP_FN_OVERFLOW;
    *out=(T)x; return VCLP_FN_OK;
}
static vclp_fn_status_t E_LOCAL(vec)(double x,double y,E_TYPE(vec2) *out)
{
    if (!E_LOCAL(fits)(x)||!E_LOCAL(fits)(y)) return VCLP_FN_OVERFLOW;
    E_TYPE(vec2) v={(T)x,(T)y}; *out=v; return VCLP_FN_OK;
}
vclp_fn_status_t E_FN(slip_ratio)(T vx,T wheel_v,T min_speed,T *out)
{
    E_CHECK(out,vx,wheel_v,min_speed); E_DOMAIN(min_speed>0&&fabs((double)vx)>=min_speed);
    double v=vx,w=wheel_v; return E_LOCAL(put)((w>=0)==(v>=0)?(w-v)/v:w/v-1.0,out);
}
vclp_fn_status_t E_FN(slip_angle)(T vx,T vy,T min_speed,T *out)
{
    E_CHECK(out,vx,vy,min_speed); E_DOMAIN(min_speed>0&&fabs((double)vx)>=min_speed);
    return E_LOCAL(put)(-atan2((double)vy,fabs((double)vx)),out);
}
vclp_fn_status_t E_FN(wheel_speed)(T omega,T radius,T *out)
{ E_CHECK(out,omega,radius); E_DOMAIN(radius>0); return E_LOCAL(put)((double)omega*radius,out); }
vclp_fn_status_t E_FN(wheel_omega)(T speed,T radius,T *out)
{ E_CHECK(out,speed,radius); E_DOMAIN(radius>0); return E_LOCAL(put)((double)speed/radius,out); }
vclp_fn_status_t E_FN(rolling_radius)(T speed,T omega,T min_omega,T *out)
{
    E_CHECK(out,speed,omega,min_omega); E_DOMAIN(min_omega>0&&fabs((double)omega)>=min_omega);
    double r; vclp_fn_status_t st=vclp_fn_safe_div_f64(speed,omega,min_omega,&r); if(st) return st;
    E_DOMAIN(r>0); if(E_LOCAL(fits)(r)&&(T)r==0) return VCLP_FN_DOMAIN;
    return E_LOCAL(put)(r,out);
}
vclp_fn_status_t E_FN(rotate2)(T x,T y,T yaw,uint32_t inverse,E_TYPE(vec2) *out)
{
    E_CHECK(out,x,y,yaw); E_DOMAIN(inverse<=1u);
    double a=inverse?-(double)yaw:(double)yaw,c=cos(a),s=sin(a);
    return E_LOCAL(vec)(c*x-s*y,s*x+c*y,out);
}
vclp_fn_status_t E_FN(wheel_frame)(T vx,T vy,T yaw_rate,T wheel_x,T wheel_y,T steer,E_TYPE(vec2) *out)
{
    E_CHECK(out,vx,vy,yaw_rate,wheel_x,wheel_y,steer);
    double x=(double)vx-(double)yaw_rate*wheel_y,y=(double)vy+(double)yaw_rate*wheel_x;
    double c=cos((double)steer),s=sin((double)steer);
    return E_LOCAL(vec)(c*x+s*y,-s*x+c*y,out);
}
vclp_fn_status_t E_FN(yaw_rate)(T speed,T wheelbase,T steer,T *out)
{
    E_CHECK(out,speed,wheelbase,steer); double w; vclp_fn_status_t st=eng_yaw(speed,wheelbase,steer,&w);
    return st==VCLP_FN_OK?E_LOCAL(put)(w,out):st;
}
vclp_fn_status_t E_FN(bicycle_step)(T x,T y,T yaw,T speed,T wheelbase,T steer,T dt,E_TYPE(pose) *out)
{
    E_CHECK(out,x,y,yaw,speed,wheelbase,steer,dt); E_DOMAIN(dt>0);
    double w; vclp_fn_status_t st=eng_yaw(speed,wheelbase,steer,&w); if(st) return st;
    double da=w*dt,half=0.5*da,mid=(double)yaw+half,angle=(double)yaw+da;
    if(!eng_finite(da,mid)||!isfinite(angle)) return VCLP_FN_OVERFLOW;
    double sinc=half==0.0?1.0:sin(half)/half,dist=(double)speed*dt*sinc;
    double nx=(double)x+dist*cos(mid),ny=(double)y+dist*sin(mid);
    if(!E_LOCAL(fits)(nx)||!E_LOCAL(fits)(ny)||!E_LOCAL(fits)(angle)) return VCLP_FN_OVERFLOW;
    E_TYPE(pose) v={(T)nx,(T)ny,(T)angle}; *out=v; return VCLP_FN_OK;
}
vclp_fn_status_t E_FN(mech_power)(T torque,T omega,T *out)
{ E_CHECK(out,torque,omega); return E_LOCAL(put)((double)torque*omega,out); }
static vclp_fn_status_t E_LOCAL(div)(T a,T b,T minimum,T *out)
{
    E_CHECK(out,a,b,minimum); E_DOMAIN(minimum>0);
    double v; vclp_fn_status_t st=vclp_fn_safe_div_f64(a,b,minimum,&v);
    return st?st:E_LOCAL(put)(v,out);
}
vclp_fn_status_t E_FN(torque_from_power)(T power,T omega,T min_omega,T *out)
{ return E_LOCAL(div)(power,omega,min_omega,out); }
vclp_fn_status_t E_FN(omega_from_power)(T power,T torque,T min_torque,T *out)
{ return E_LOCAL(div)(power,torque,min_torque,out); }
vclp_fn_status_t E_FN(gear_ratio)(T input_omega,T output_omega,T min_omega,T *out)
{ return E_LOCAL(div)(input_omega,output_omega,min_omega,out); }
vclp_fn_status_t E_FN(electrical_power)(T voltage,T current,T *out)
{ E_CHECK(out,voltage,current); E_DOMAIN(voltage>=0); return E_LOCAL(put)((double)voltage*current,out); }
vclp_fn_status_t E_FN(efficiency_power)(T power,T eta_motor,T eta_regen,T *out)
{
    E_CHECK(out,power,eta_motor,eta_regen); E_DOMAIN(eng_eta(eta_motor,eta_regen));
    return E_LOCAL(put)(power>=0?(double)power*eta_motor:(double)power/eta_regen,out);
}
vclp_fn_status_t E_FN(dc_power)(T shaft_power,T eta_motor,T eta_regen,T *out)
{
    E_CHECK(out,shaft_power,eta_motor,eta_regen); E_DOMAIN(eng_eta(eta_motor,eta_regen));
    return E_LOCAL(put)(shaft_power>=0?(double)shaft_power/eta_motor:(double)shaft_power*eta_regen,out);
}
vclp_fn_status_t E_FN(efficiency_ratio)(T dc_power,T shaft_power,T min_input_power,T *out)
{
    E_CHECK(out,dc_power,shaft_power,min_input_power); E_DOMAIN(min_input_power>0);
    E_DOMAIN((dc_power>=0&&shaft_power>=0)||(dc_power<=0&&shaft_power<=0));
    double input=dc_power>=0&&shaft_power>=0?(double)dc_power:-(double)shaft_power;
    double output=dc_power>=0&&shaft_power>=0?(double)shaft_power:-(double)dc_power;
    E_DOMAIN(input>=min_input_power&&output<=input);
    return E_LOCAL(put)(output/input,out);
}
vclp_fn_status_t E_FN(gear)(T omega,T torque,T ratio,T eta_motor,T eta_regen,uint32_t flow,E_TYPE(shaft) *out)
{
    E_CHECK(out,omega,torque,ratio,eta_motor,eta_regen); E_DOMAIN(ratio!=0&&eng_eta(eta_motor,eta_regen)&&flow<=1u);
    if(omega!=0&&torque!=0) { int positive=(omega>0)==(torque>0); E_DOMAIN(positive==(flow==VCLP_FN_ENG_MOTORING)); }
    double w=(double)omega/ratio,t=(double)torque*ratio;
    t=flow==VCLP_FN_ENG_MOTORING?t*eta_motor:t/eta_regen;
    if(!E_LOCAL(fits)(w)||!E_LOCAL(fits)(t)) return VCLP_FN_OVERFLOW;
    E_TYPE(shaft) v={(T)w,(T)t}; *out=v; return VCLP_FN_OK;
}
vclp_fn_status_t E_FN(resistance)(T delta_v,T delta_i,T min_delta_i,T *out)
{
    E_CHECK(out,delta_v,delta_i,min_delta_i); E_DOMAIN(min_delta_i>0&&fabs((double)delta_i)>=min_delta_i);
    double r; vclp_fn_status_t st=vclp_fn_safe_div_f64(-(double)delta_v,delta_i,min_delta_i,&r); if(st) return st;
    E_DOMAIN(r>=0); return E_LOCAL(put)(r,out);
}
vclp_fn_status_t E_FN(integral_init)(vclp_fn_eng_integral_t *s,T previous)
{
    E_CHECK(s,previous); vclp_fn_eng_integral_t n={0,0,0,0,previous,1}; *s=n; return VCLP_FN_OK;
}
vclp_fn_status_t E_FN(integral_step)(vclp_fn_eng_integral_t *s,T current,T dt)
{ E_CHECK(s,current,dt); return eng_integrate(s,current,dt); }
vclp_fn_status_t E_FN(battery_init)(vclp_fn_eng_battery_t *s,T capacity_c,T soc,T current,T voltage)
{
    E_CHECK(s,capacity_c,soc,current,voltage); E_DOMAIN(capacity_c>0&&soc>=0&&soc<=1&&voltage>=0);
    double p=(double)current*voltage; if(!isfinite(p)) return VCLP_FN_OVERFLOW;
    vclp_fn_eng_battery_t n={{0,0,0,0,current,1},{0,0,0,0,p,1},capacity_c,soc,soc,0,0,1}; *s=n; return VCLP_FN_OK;
}
vclp_fn_status_t E_FN(battery_step)(vclp_fn_eng_battery_t *s,T current,T voltage,T dt)
{
    E_CHECK(s,current,voltage,dt); E_DOMAIN(voltage>=0&&dt>0);
    if(s->initialized!=1u) return s->initialized==0u?VCLP_FN_NOT_INITIALIZED:VCLP_FN_DOMAIN;
    E_DOMAIN(isfinite(s->capacity_c)&&s->capacity_c>0&&isfinite(s->soc_initial)&&s->soc_initial>=0&&s->soc_initial<=1&&isfinite(s->soc)&&s->soc>=0&&s->soc<=1&&eng_finite(s->net_charge,s->net_comp));
    double p=(double)current*voltage; if(!isfinite(p)) return VCLP_FN_OVERFLOW;
    vclp_fn_eng_battery_t n=*s; vclp_fn_status_t st;
    if(n.charge.initialized!=1u||n.energy.initialized!=1u||!eng_integral_valid(&n.charge)||!eng_integral_valid(&n.energy)) return VCLP_FN_DOMAIN;
    /* If current changes sign, check SOC at the interior extremum as well. */
    if((n.charge.previous>0&&current<0)||(n.charge.previous<0&&current>0)) {
        double pos,neg; st=eng_areas(n.charge.previous,current,dt,&pos,&neg); if(st) return st;
        double extreme=n.soc_initial-((n.net_charge-n.net_comp)+(n.charge.previous>0?pos:-neg))/n.capacity_c;
        if(!isfinite(extreme)) return VCLP_FN_OVERFLOW;
        E_DOMAIN(extreme>=0&&extreme<=1);
    }
    double signed_area=(0.5*n.charge.previous+0.5*(double)current)*dt;
    if(!isfinite(signed_area)||!eng_kahan(&n.net_charge,&n.net_comp,signed_area,0)) return VCLP_FN_OVERFLOW;
    st=eng_integrate(&n.charge,current,dt); if(st) return st;
    st=eng_integrate(&n.energy,p,dt); if(st) return st;
    /* Independently compensated signed net avoids subtracting two large throughputs. */
    double soc=n.soc_initial-(n.net_charge-n.net_comp)/n.capacity_c; if(!isfinite(soc)) return VCLP_FN_OVERFLOW;
    E_DOMAIN(soc>=0.0&&soc<=1.0); n.soc=soc; *s=n; return VCLP_FN_OK;
}
vclp_fn_status_t E_FN(heat_capacity)(T mass,T specific_heat,T *out)
{ E_CHECK(out,mass,specific_heat); E_DOMAIN(mass>0&&specific_heat>0); double c=(double)mass*specific_heat; E_DOMAIN(c>0); if(E_LOCAL(fits)(c)&&(T)c==0) return VCLP_FN_DOMAIN; return E_LOCAL(put)(c,out); }
vclp_fn_status_t E_FN(heat_balance)(T temperature,T ambient,T resistance,T heat_input,T *out)
{
    E_CHECK(out,temperature,ambient,resistance,heat_input); E_DOMAIN(temperature>=0&&ambient>=0&&resistance>0);
    return E_LOCAL(put)((double)heat_input-((double)temperature-ambient)/resistance,out);
}
vclp_fn_status_t E_FN(thermal_mass)(T temperature,T heat_input,T heat_capacity,T dt,T *out)
{
    E_CHECK(out,temperature,heat_input,heat_capacity,dt); E_DOMAIN(temperature>=0&&heat_capacity>0&&dt>0);
    double x=(double)temperature+((double)heat_input/heat_capacity)*dt;
    if(!isfinite(x)) return VCLP_FN_OVERFLOW;
    E_DOMAIN(x>=0); return E_LOCAL(put)(x,out);
}
vclp_fn_status_t E_FN(thermal_rc)(T temperature,T ambient,T heat_input,T resistance,T heat_capacity,T dt,T *out)
{
    E_CHECK(out,temperature,ambient,heat_input,resistance,heat_capacity,dt);
    E_DOMAIN(temperature>=0&&ambient>=0&&resistance>0&&heat_capacity>0&&dt>0);
    double tau=(double)resistance*heat_capacity,eq=(double)ambient+(double)heat_input*resistance;
    if(!eng_finite(tau,eq)) return VCLP_FN_OVERFLOW;
    E_DOMAIN(tau>0&&eq>=0);
    double alpha=-expm1(-(double)dt/tau);
    double next; vclp_fn_status_t st=vclp_fn_lerp_f64(temperature,eq,alpha,&next);
    return st?st:E_LOCAL(put)(next,out);
}
vclp_fn_status_t E_FN(derating)(T temperature,T start,T stop,T *out)
{
    E_CHECK(out,temperature,start,stop); E_DOMAIN(temperature>=0&&start>=0&&stop>start);
    /* Piecewise exact boundary behavior; avoids overflow outside interval. */
    double v=temperature<=start?1.0:temperature>=stop?0.0:((double)stop-temperature)/((double)stop-start);
    return E_LOCAL(put)(v,out);
}
vclp_fn_status_t E_FN(brake_force)(T pressure,T effective_clamp_area,T *out)
{ E_CHECK(out,pressure,effective_clamp_area); E_DOMAIN(pressure>=0&&effective_clamp_area>0); return E_LOCAL(put)((double)pressure*effective_clamp_area,out); }
vclp_fn_status_t E_FN(brake_torque)(T normal_force,T friction,T effective_radius,T *out)
{ E_CHECK(out,normal_force,friction,effective_radius); E_DOMAIN(normal_force>=0&&friction>=0&&effective_radius>0); return E_LOCAL(put)((double)normal_force*friction*effective_radius,out); }
vclp_fn_status_t E_FN(brake_power)(T torque,T omega,T *out)
{
    E_CHECK(out,torque,omega); E_DOMAIN(torque==0||omega==0||((torque>0)!=(omega>0)));
    return E_LOCAL(put)(-(double)torque*omega,out);
}
vclp_fn_status_t E_FN(brake_energy_step)(vclp_fn_eng_integral_t *s,T torque,T omega,T dt)
{
    E_CHECK(s,torque,omega,dt); E_DOMAIN(dt>0&&(torque==0||omega==0||((torque>0)!=(omega>0))));
    if(s->initialized!=1u) return s->initialized==0u?VCLP_FN_NOT_INITIALIZED:VCLP_FN_DOMAIN;
    E_DOMAIN(s->previous>=0&&s->negative==0);
    double p=-(double)torque*omega; if(!isfinite(p)) return VCLP_FN_OVERFLOW;
    return eng_integrate(s,p,dt);
}
vclp_fn_status_t E_FN(range)(T value,T lo,T hi,uint32_t *out)
{ E_CHECK(out,value,lo,hi); E_DOMAIN(lo<=hi); *out=(uint32_t)(value>=lo&&value<=hi); return VCLP_FN_OK; }
static vclp_fn_status_t E_LOCAL(plaus)(double magnitude,double maximum,E_TYPE(plausibility) *out)
{
    if(!E_LOCAL(fits)(magnitude)) return VCLP_FN_OVERFLOW;
    E_TYPE(plausibility) v={(T)magnitude,(uint32_t)(magnitude<=maximum)}; *out=v; return VCLP_FN_OK;
}
vclp_fn_status_t E_FN(rate)(T value,T previous,T dt,T max_rate,E_TYPE(plausibility) *out)
{ E_CHECK(out,value,previous,dt,max_rate); E_DOMAIN(dt>0&&max_rate>=0); return E_LOCAL(plaus)(fabs((double)value-previous)/dt,max_rate,out); }
vclp_fn_status_t E_FN(deviation)(T a,T b,T max_deviation,E_TYPE(plausibility) *out)
{ E_CHECK(out,a,b,max_deviation); E_DOMAIN(max_deviation>=0); return E_LOCAL(plaus)(fabs((double)a-b),max_deviation,out); }
vclp_fn_status_t E_FN(convert)(T value,uint32_t unit,uint32_t direction,T *out)
{
    E_CHECK(out,value); E_DOMAIN(direction<=1u);
    double f=1.0,v=value;
    switch(unit) {
        case VCLP_FN_ENG_RPM:f=VCLP_FN_PI_F64/30.0;break;
        case VCLP_FN_ENG_KMH:f=1.0/3.6;break;
        case VCLP_FN_ENG_DEG:f=VCLP_FN_PI_F64/180.0;break;
        case VCLP_FN_ENG_BAR:f=100000.0;break;
        case VCLP_FN_ENG_AH:case VCLP_FN_ENG_WH:f=3600.0;break;
        case VCLP_FN_ENG_PERCENT:f=0.01;break;
        case VCLP_FN_ENG_CELSIUS:
            if(direction==VCLP_FN_ENG_TO_SI) { E_DOMAIN(v>=-(double)(T)273.15); return E_LOCAL(put)(v==-(double)(T)273.15?0.0:v+273.15,out); }
            E_DOMAIN(v>=0); return E_LOCAL(put)(v-273.15,out);
        default:return VCLP_FN_DOMAIN;
    }
    return E_LOCAL(put)(direction==VCLP_FN_ENG_TO_SI?v*f:v/f,out);
}
vclp_fn_status_t E_FN(long_transfer)(T mass,T ax,T cg_height,T wheelbase,T *out)
{ E_CHECK(out,mass,ax,cg_height,wheelbase); E_DOMAIN(mass>0&&cg_height>=0&&wheelbase>0); return E_LOCAL(put)((double)mass*ax*((double)cg_height/wheelbase),out); }
vclp_fn_status_t E_FN(lat_transfer)(T effective_mass,T ay,T effective_height,T track,T *out)
{ E_CHECK(out,effective_mass,ay,effective_height,track); E_DOMAIN(effective_mass>0&&effective_height>=0&&track>0); return E_LOCAL(put)((double)effective_mass*ay*((double)effective_height/track),out); }
vclp_fn_status_t E_FN(friction_ellipse)(T fx,T fy,T fx_limit,T fy_limit,T *out)
{ E_CHECK(out,fx,fy,fx_limit,fy_limit); E_DOMAIN(fx_limit>0&&fy_limit>0); return E_LOCAL(put)(hypot((double)fx/fx_limit,(double)fy/fy_limit),out); }
vclp_fn_status_t E_FN(friction_circle)(T fx,T fy,T normal_load,T mu,T *out)
{
    E_CHECK(out,fx,fy,normal_load,mu); E_DOMAIN(normal_load>0&&mu>0);
    double cap=(double)normal_load*mu; if(!isfinite(cap)) return VCLP_FN_OVERFLOW;
    E_DOMAIN(cap>0); return E_LOCAL(put)(hypot((double)fx/cap,(double)fy/cap),out);
}
vclp_fn_status_t E_FN(battery_limits)(T voc,T resistance,T vmin,T vmax,T discharge_current,T charge_current,E_TYPE(battery_limits) *out)
{
    E_CHECK(out,voc,resistance,vmin,vmax,discharge_current,charge_current);
    E_DOMAIN(vmin>=0&&vmax>=vmin&&voc>=vmin&&voc<=vmax&&resistance>=0&&discharge_current>=0&&charge_current>=0);
    double id=discharge_current,ic=charge_current,r=resistance,v=voc;
    if(r>0) { id=eng_min(id,((double)voc-vmin)/r); id=eng_min(id,(0.5*v)/r); ic=eng_min(ic,((double)vmax-voc)/r); }
    double pd=id*(v-id*r),pc=ic*(v+ic*r);
    if(!E_LOCAL(fits)(id)||!E_LOCAL(fits)(ic)||!E_LOCAL(fits)(pd)||!E_LOCAL(fits)(pc)) return VCLP_FN_OVERFLOW;
    E_TYPE(battery_limits) n={(T)id,(T)ic,(T)pd,(T)pc}; *out=n; return VCLP_FN_OK;
}
vclp_fn_status_t E_FN(torque_limit)(T omega,T torque_limit,T power_limit,uint32_t flow,T *out)
{
    E_CHECK(out,omega,torque_limit,power_limit); E_DOMAIN(torque_limit>=0&&power_limit>=0&&flow<=1u);
    double v=omega==0?(flow==VCLP_FN_ENG_GENERATING?0.0:(double)torque_limit):eng_min(torque_limit,(double)power_limit/fabs((double)omega));
    return E_LOCAL(put)(v,out);
}
#undef E_CAT_
#undef E_CAT
#undef E_FN
#undef E_TYPE
#undef E_LOCAL
#undef E_CHECK
#undef E_DOMAIN
