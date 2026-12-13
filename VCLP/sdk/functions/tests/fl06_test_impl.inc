#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define FN(n) CAT(vclp_fn_eng_##n##_,S)
#define TYPE(n) CAT(CAT(vclp_fn_eng_##n##_,S),_t)
#define TEST(n) CAT(n##_,S)
#define C(x) ((T)(x))
#define OK(x) CHECK((x)==VCLP_FN_OK)
#define NEAR(a,b) CHECK(fabs((double)(a)-(double)(b))<=TOL*fmax(1.0,fabs((double)(b))))
static void TEST(vehicle)(void)
{
    T y=0; TYPE(vec2) v; TYPE(pose) p;
    OK(FN(slip_ratio)(10,12,1,&y)); NEAR(y,.2);
    OK(FN(slip_ratio)(-10,-12,1,&y)); NEAR(y,.2);
    OK(FN(slip_ratio)(-10,-8,1,&y)); NEAR(y,-.2);
    OK(FN(slip_ratio)(10,0,1,&y)); NEAR(y,-1);
    OK(FN(slip_angle)(-10,1,1,&y)); NEAR(y,-atan(.1));
    OK(FN(wheel_speed)(-100,C(.3),&y)); NEAR(y,-30);
    OK(FN(wheel_omega)(-30,C(.3),&y)); NEAR(y,-100);
    OK(FN(rolling_radius)(-30,-100,1,&y)); NEAR(y,.3);
    OK(FN(rotate2)(2,3,C(1.5707963267948966),0,&v)); NEAR(v.x,-3); NEAR(v.y,2);
    OK(FN(rotate2)(v.x,v.y,C(1.5707963267948966),1,&v)); NEAR(v.x,2); NEAR(v.y,3);
    OK(FN(wheel_frame)(10,1,2,3,4,0,&v)); NEAR(v.x,2); NEAR(v.y,7);
    OK(FN(yaw_rate)(-10,2,C(.2),&y)); NEAR(y,-5*tan((double)C(.2)));
    OK(FN(bicycle_step)(1,2,0,-10,2,0,C(.2),&p)); NEAR(p.x,-1); NEAR(p.y,2); NEAR(p.yaw,0);
    OK(FN(long_transfer)(1000,10,C(.5),2,&y)); NEAR(y,2500);
    OK(FN(lat_transfer)(500,-10,C(.5),2,&y)); NEAR(y,-1250);
    OK(FN(friction_circle)(3,4,5,1,&y)); NEAR(y,1);
    OK(FN(friction_ellipse)(-3,4,3,4,&y)); NEAR(y,sqrt(2));
}
static void TEST(power)(void)
{
    T y=0; TYPE(shaft) sh; TYPE(battery_limits) l; vclp_fn_eng_integral_t s; vclp_fn_eng_battery_t b;
    OK(FN(mech_power)(-200,-100,&y)); NEAR(y,20000);
    OK(FN(torque_from_power)(20000,-100,1,&y)); NEAR(y,-200);
    OK(FN(omega_from_power)(-20000,-200,1,&y)); NEAR(y,100);
    OK(FN(gear_ratio)(100,-20,1,&y)); NEAR(y,-5);
    OK(FN(electrical_power)(400,-100,&y)); NEAR(y,-40000);
    OK(FN(efficiency_power)(100,C(.8),C(.5),&y)); NEAR(y,80);
    OK(FN(efficiency_power)(-100,C(.8),C(.5),&y)); NEAR(y,-200);
    OK(FN(dc_power)(-200,C(.8),C(.5),&y)); NEAR(y,-100);
    OK(FN(dc_power)(80,C(.8),C(.5),&y)); NEAR(y,100);
    OK(FN(efficiency_ratio)(100,80,1,&y)); NEAR(y,.8);
    OK(FN(efficiency_ratio)(-100,-200,1,&y)); NEAR(y,.5);
    OK(FN(gear)(100,20,-5,C(.8),C(.5),0,&sh)); NEAR(sh.omega,-20); NEAR(sh.torque,-80);
    OK(FN(gear)(100,-20,-5,C(.8),C(.5),1,&sh)); NEAR(sh.torque,200); NEAR(sh.omega,-20);
    OK(FN(gear)(0,-20,5,C(.8),C(.5),0,&sh)); NEAR(sh.torque,-80);
    OK(FN(resistance)(-10,100,1,&y)); NEAR(y,.1);
    OK(FN(resistance)(10,-100,1,&y)); NEAR(y,.1);
    OK(FN(integral_init)(&s,4)); OK(FN(integral_step)(&s,-2,3)); NEAR(s.positive,4); NEAR(s.negative,1);
    OK(FN(integral_step)(&s,-2,2)); NEAR(s.positive,4); NEAR(s.negative,5);
    OK(FN(battery_init)(&b,1000,C(.5),4,100)); OK(FN(battery_step)(&b,-2,100,3));
    NEAR(b.charge.positive,4); NEAR(b.charge.negative,1); NEAR(b.energy.positive,400); NEAR(b.energy.negative,100); NEAR(b.soc,.497);
    OK(FN(battery_limits)(400,1,300,450,500,500,&l)); NEAR(l.discharge_current,100); NEAR(l.charge_current,50); NEAR(l.discharge_power,30000); NEAR(l.charge_power,22500);
    OK(FN(battery_limits)(400,1,0,450,500,500,&l)); NEAR(l.discharge_current,200); NEAR(l.discharge_power,40000);
    OK(FN(battery_limits)(400,0,300,450,50,20,&l)); NEAR(l.discharge_power,20000); NEAR(l.charge_power,8000);
    OK(FN(torque_limit)(-100,200,10000,1,&y)); NEAR(y,100);
    OK(FN(torque_limit)(0,200,0,0,&y)); NEAR(y,200);
    OK(FN(torque_limit)(0,200,10000,1,&y)); NEAR(y,0);
    OK(FN(brake_force)(1000000,C(.001),&y)); NEAR(y,1000);
    OK(FN(brake_torque)(1000,C(.4),C(.2),&y)); NEAR(y,80);
    OK(FN(brake_power)(80,-100,&y)); NEAR(y,8000);
    OK(FN(brake_power)(-80,100,&y)); NEAR(y,8000);
    OK(FN(integral_init)(&s,y)); OK(FN(brake_energy_step)(&s,-80,100,3)); NEAR(s.positive,24000); NEAR(s.negative,0);
}
static void TEST(thermal)(void)
{
    T y; uint32_t pass; TYPE(plausibility) q;
    OK(FN(heat_capacity)(10,500,&y)); NEAR(y,5000);
    OK(FN(heat_balance)(350,300,C(.5),100,&y)); NEAR(y,0);
    OK(FN(thermal_mass)(300,500,1000,2,&y)); NEAR(y,301);
    OK(FN(thermal_rc)(300,300,100,C(.5),100,50,&y)); NEAR(y,300+50*(1-exp(-1)));
    OK(FN(thermal_rc)(350,300,100,C(.5),100,50,&y)); NEAR(y,350);
    OK(FN(derating)(350,300,400,&y)); NEAR(y,.5);
    OK(FN(derating)(200,300,400,&y)); NEAR(y,1);
    OK(FN(derating)(500,300,400,&y)); NEAR(y,0);
    OK(FN(range)(3,1,3,&pass)); CHECK(pass==1);
    OK(FN(range)(4,1,3,&pass)); CHECK(pass==0);
    OK(FN(rate)(-10,10,2,9,&q)); NEAR(q.magnitude,10); CHECK(q.plausible==0);
    OK(FN(deviation)(-2,2,4,&q)); NEAR(q.magnitude,4); CHECK(q.plausible==1);
    OK(FN(convert)(60,VCLP_FN_ENG_RPM,0,&y)); NEAR(y,2*acos(-1));
    OK(FN(convert)(36,VCLP_FN_ENG_KMH,0,&y)); NEAR(y,10);
    OK(FN(convert)(180,VCLP_FN_ENG_DEG,0,&y)); NEAR(y,acos(-1));
    OK(FN(convert)(1,VCLP_FN_ENG_BAR,0,&y)); NEAR(y,100000);
    OK(FN(convert)(1,VCLP_FN_ENG_AH,0,&y)); NEAR(y,3600);
    OK(FN(convert)(1,VCLP_FN_ENG_WH,0,&y)); NEAR(y,3600);
    OK(FN(convert)(C(-273.15),VCLP_FN_ENG_CELSIUS,0,&y)); NEAR(y,0);
    OK(FN(convert)(0,VCLP_FN_ENG_CELSIUS,1,&y)); NEAR(y,-273.15);
    OK(FN(convert)(50,VCLP_FN_ENG_PERCENT,0,&y)); NEAR(y,.5);
}
static void TEST(errors)(void)
{
    T y=17; uint32_t r=5; TYPE(vec2) v={11,12}; TYPE(pose) p={1,2,3}; TYPE(shaft) sh={1,2}; TYPE(battery_limits) lim={1,2,3,4}; TYPE(plausibility) q={17,5};
    CHECK(FN(slip_ratio)(0,0,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(slip_ratio)(1,1,0,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(slip_angle)(C(NAN),0,1,&y)==VCLP_FN_NONFINITE&&y==17);
    CHECK(FN(wheel_speed)(MAXVAL,MAXVAL,&y)==VCLP_FN_OVERFLOW&&y==17);
    CHECK(FN(wheel_omega)(1,0,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(rolling_radius)(1,-1,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(rotate2)(1,2,3,2,&v)==VCLP_FN_DOMAIN&&v.x==11&&v.y==12);
    CHECK(FN(wheel_frame)(1,1,MAXVAL,MAXVAL,MAXVAL,1,&v)==VCLP_FN_OVERFLOW&&v.x==11&&v.y==12);
    CHECK(FN(bicycle_step)(1,2,3,1,0,0,1,&p)==VCLP_FN_DOMAIN&&p.x==1&&p.y==2&&p.yaw==3);
    CHECK(FN(bicycle_step)(1,2,3,MAXVAL,1,0,MAXVAL,&p)==VCLP_FN_OVERFLOW&&p.x==1&&p.y==2&&p.yaw==3);
    CHECK(FN(yaw_rate)(1,1,C(2),&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(mech_power)(1,1,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(FN(electrical_power)(-1,2,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(efficiency_power)(1,0,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(efficiency_ratio)(10,11,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(gear)(10,-1,2,1,1,0,&sh)==VCLP_FN_DOMAIN&&sh.omega==1&&sh.torque==2);
    CHECK(FN(resistance)(1,1,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(resistance)(-1,0,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(heat_capacity)(0,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(thermal_mass)(0,-1,1,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(thermal_rc)(1,1,0,0,1,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(derating)(1,1,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(brake_force)(1,-1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(brake_torque)(1,1,0,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(brake_power)(1,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(range)(1,2,1,&r)==VCLP_FN_DOMAIN&&r==5);
    CHECK(FN(rate)(1,2,0,1,&q)==VCLP_FN_DOMAIN&&q.magnitude==17&&q.plausible==5);
    CHECK(FN(deviation)(MAXVAL,-MAXVAL,1,&q)==VCLP_FN_OVERFLOW&&q.magnitude==17&&q.plausible==5);
    CHECK(FN(convert)(-274,VCLP_FN_ENG_CELSIUS,0,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(convert)(1,99,0,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(long_transfer)(1,1,1,0,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(lat_transfer)(1,1,-1,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(friction_circle)(1,1,0,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(friction_ellipse)(1,1,0,1,&y)==VCLP_FN_DOMAIN&&y==17);
    CHECK(FN(battery_limits)(500,1,100,400,1,1,&lim)==VCLP_FN_DOMAIN&&lim.discharge_current==1&&lim.charge_power==4);
    CHECK(FN(battery_limits)(MAXVAL,0,0,MAXVAL,MAXVAL,MAXVAL,&lim)==VCLP_FN_OVERFLOW&&lim.discharge_current==1&&lim.charge_power==4);
    CHECK(FN(torque_limit)(1,1,-1,0,&y)==VCLP_FN_DOMAIN&&y==17);
    vclp_fn_eng_integral_t s={0},snapshot; CHECK(FN(integral_step)(&s,1,1)==VCLP_FN_NOT_INITIALIZED);
    OK(FN(integral_init)(&s,MAXVAL)); memcpy(&snapshot,&s,sizeof s);
    CHECK(FN(integral_step)(&s,C(INFINITY),1)==VCLP_FN_NONFINITE&&!memcmp(&s,&snapshot,sizeof s));
    CHECK(FN(integral_step)(&s,MAXVAL,0)==VCLP_FN_DOMAIN&&!memcmp(&s,&snapshot,sizeof s));
    s.positive=DBL_MAX;s.previous=DBL_MAX;memcpy(&snapshot,&s,sizeof s);
    CHECK(FN(integral_step)(&s,1,2)==VCLP_FN_OVERFLOW&&!memcmp(&s,&snapshot,sizeof s));
    vclp_fn_eng_battery_t b,old; OK(FN(battery_init)(&b,100,C(.1),100,100));memcpy(&old,&b,sizeof b);
    CHECK(FN(battery_step)(&b,100,100,1)==VCLP_FN_DOMAIN&&!memcmp(&b,&old,sizeof b));
    /* Zero final net charge, but interior SOC below zero must still reject. */
    CHECK(FN(battery_step)(&b,-100,100,1)==VCLP_FN_DOMAIN&&!memcmp(&b,&old,sizeof b));
    CHECK(FN(battery_step)(&b,0,C(NAN),1)==VCLP_FN_NONFINITE&&!memcmp(&b,&old,sizeof b));
    OK(FN(battery_init)(&b,100,C(.9),-100,100));memcpy(&old,&b,sizeof b);
    CHECK(FN(battery_step)(&b,-100,100,1)==VCLP_FN_DOMAIN&&!memcmp(&b,&old,sizeof b));
    CHECK(FN(battery_step)(&b,100,100,1)==VCLP_FN_DOMAIN&&!memcmp(&b,&old,sizeof b));
    OK(FN(battery_init)(&b,MAXVAL,C(.5),1,MAXVAL));memcpy(&old,&b,sizeof b);
    /* Failure in the energy accumulator after charge update (both profiles). */
    b.energy.positive=DBL_MAX;b.energy.previous=DBL_MAX;memcpy(&old,&b,sizeof b);
    CHECK(FN(battery_step)(&b,1,MAXVAL,2)==VCLP_FN_OVERFLOW&&!memcmp(&b,&old,sizeof b));
}
static void TEST(long)(void)
{
    vclp_fn_eng_battery_t b; vclp_fn_eng_integral_t s;
    OK(FN(battery_init)(&b,1000000,C(.5),1,400)); OK(FN(integral_init)(&s,1));
    for(int i=0;i<1000000;i++) { OK(FN(battery_step)(&b,1,400,C(.01))); OK(FN(integral_step)(&s,1,C(.01))); }
    double q=1000000.0*(double)C(.01); CHECK(fabs(b.net_charge-q)<1e-8); CHECK(fabs(b.charge.positive-q)<1e-8); CHECK(fabs(b.energy.positive-400*q)<1e-6); CHECK(fabs(b.soc-(.5-q/1000000))<1e-12); CHECK(fabs(s.positive-q)<1e-8);
    for(int i=0;i<100000;i++) { OK(FN(battery_step)(&b,-1,400,C(.01))); OK(FN(battery_step)(&b,1,400,C(.01))); }
    CHECK(fabs(b.net_charge-q)<1e-8); CHECK(fabs(b.soc-(.5-q/1000000))<1e-12);
}
/* Text probe: code + fixed arity data, outputs one row per operation. */
static int TEST(probe)(void)
{
    int op; double a[8]; T y; TYPE(vec2) v; TYPE(pose) p; TYPE(shaft) sh; TYPE(battery_limits) l; TYPE(plausibility) q; uint32_t flag;
    vclp_fn_eng_integral_t in={0}; vclp_fn_eng_battery_t b={0};
    while(scanf("%d",&op)==1) {
        CHECK(op>=0&&op<=31);
        for(int i=0;i<8;i++) CHECK(scanf("%lf",&a[i])==1);
        vclp_fn_status_t rc=0; y=0;
#define A(i) ((T)a[i])
#define U(i) ((uint32_t)a[i])
#define SCALAR(call) do { rc=(call); printf("%d %.17g\n",rc,(double)y); } while(0)
        switch(op) {
            case 0:SCALAR(FN(slip_ratio)(A(0),A(1),A(2),&y));break;
            case 1:SCALAR(FN(slip_angle)(A(0),A(1),A(2),&y));break;
            case 2:SCALAR(FN(wheel_speed)(A(0),A(1),&y));break;
            case 3:SCALAR(FN(wheel_omega)(A(0),A(1),&y));break;
            case 4:SCALAR(FN(rolling_radius)(A(0),A(1),A(2),&y));break;
            case 5:OK(FN(rotate2)(A(0),A(1),A(2),U(3),&v));printf("0 %.17g %.17g\n",(double)v.x,(double)v.y);break;
            case 6:OK(FN(wheel_frame)(A(0),A(1),A(2),A(3),A(4),A(5),&v));printf("0 %.17g %.17g\n",(double)v.x,(double)v.y);break;
            case 7:SCALAR(FN(yaw_rate)(A(0),A(1),A(2),&y));break;
            case 8:OK(FN(bicycle_step)(A(0),A(1),A(2),A(3),A(4),A(5),A(6),&p));printf("0 %.17g %.17g %.17g\n",(double)p.x,(double)p.y,(double)p.yaw);break;
            case 9:SCALAR(FN(mech_power)(A(0),A(1),&y));break;
            case 10:SCALAR(FN(efficiency_power)(A(0),A(1),A(2),&y));break;
            case 11:SCALAR(FN(dc_power)(A(0),A(1),A(2),&y));break;
            case 12:OK(FN(gear)(A(0),A(1),A(2),A(3),A(4),U(5),&sh));printf("0 %.17g %.17g\n",(double)sh.omega,(double)sh.torque);break;
            case 13:SCALAR(FN(resistance)(A(0),A(1),A(2),&y));break;
            case 14:SCALAR(FN(thermal_mass)(A(0),A(1),A(2),A(3),&y));break;
            case 15:SCALAR(FN(thermal_rc)(A(0),A(1),A(2),A(3),A(4),A(5),&y));break;
            case 16:SCALAR(FN(derating)(A(0),A(1),A(2),&y));break;
            case 17:SCALAR(FN(brake_force)(A(0),A(1),&y));break;
            case 18:SCALAR(FN(brake_torque)(A(0),A(1),A(2),&y));break;
            case 19:SCALAR(FN(brake_power)(A(0),A(1),&y));break;
            case 20:OK(FN(range)(A(0),A(1),A(2),&flag));printf("0 %u\n",flag);break;
            case 21:OK(FN(rate)(A(0),A(1),A(2),A(3),&q));printf("0 %.17g %u\n",(double)q.magnitude,q.plausible);break;
            case 22:OK(FN(deviation)(A(0),A(1),A(2),&q));printf("0 %.17g %u\n",(double)q.magnitude,q.plausible);break;
            case 23:SCALAR(FN(convert)(A(0),U(1),U(2),&y));break;
            case 24:SCALAR(FN(long_transfer)(A(0),A(1),A(2),A(3),&y));break;
            case 25:SCALAR(FN(lat_transfer)(A(0),A(1),A(2),A(3),&y));break;
            case 26:SCALAR(FN(friction_ellipse)(A(0),A(1),A(2),A(3),&y));break;
            case 27:OK(FN(battery_limits)(A(0),A(1),A(2),A(3),A(4),A(5),&l));printf("0 %.17g %.17g %.17g %.17g\n",(double)l.discharge_current,(double)l.charge_current,(double)l.discharge_power,(double)l.charge_power);break;
            case 28:SCALAR(FN(torque_limit)(A(0),A(1),A(2),U(3),&y));break;
            case 29:OK(FN(integral_init)(&in,A(0)));printf("0 0 0\n");break;
            case 30:OK(FN(integral_step)(&in,A(0),A(1)));printf("0 %.17g %.17g\n",in.positive,in.negative);break;
            case 31:
                if(U(0)==0) OK(FN(battery_init)(&b,A(1),A(2),A(3),A(4)));
                else OK(FN(battery_step)(&b,A(1),A(2),A(3)));
                printf("0 %.17g %.17g %.17g %.17g %.17g %.17g\n",b.charge.positive,b.charge.negative,b.energy.positive,b.energy.negative,b.net_charge,b.soc);break;
            default:CHECK(0);
        }
#undef A
#undef U
#undef SCALAR
    }
    CHECK(feof(stdin)); return 0;
}
#undef CAT_
#undef CAT
#undef FN
#undef TYPE
#undef TEST
#undef C
#undef OK
#undef NEAR
