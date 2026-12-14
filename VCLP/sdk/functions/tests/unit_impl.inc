#define F(n) CAT(n,SUFFIX)
#define H CAT(F(vclp_fn_hysteresis_),_t)
static int F(math_)(void) {
    T out=0;
    OK(F(vclp_fn_clamp_)(3,-1,1,&out),1);
    OK(F(vclp_fn_clamp_)(-3,-1,1,&out),-1);
    OK(F(vclp_fn_clamp_)(0,-1,1,&out),0);
    OK(F(vclp_fn_clamp_)(3,2,2,&out),2);
    OK(F(vclp_fn_lerp_)(-4,8,(T)0.25,&out),-1);
    OK(F(vclp_fn_lerp_)(8,4,0,&out),8);
    OK(F(vclp_fn_lerp_)(8,4,1,&out),4);
    OK(F(vclp_fn_bilerp_)(0,4,8,12,(T)0.25,(T)0.5,&out),5);
    OK(F(vclp_fn_bilerp_)(0,4,8,12,1,1,&out),12);
    OK(F(vclp_fn_normalize_)(5,0,20,VCLP_FN_REJECT,&out),(T)0.25);
    OK(F(vclp_fn_normalize_)(-5,0,20,VCLP_FN_CLAMP,&out),0);
    OK(F(vclp_fn_normalize_)(50,0,20,VCLP_FN_CLAMP,&out),1);
    OK(F(vclp_fn_map_)(5,0,20,20,0,VCLP_FN_REJECT,&out),15);
    OK(F(vclp_fn_map_)(5,0,20,8,8,VCLP_FN_REJECT,&out),8);
    OK(F(vclp_fn_deadband_)(-5,2,&out),-3);
    OK(F(vclp_fn_deadband_)(5,2,&out),3);
    OK(F(vclp_fn_deadband_)(2,2,&out),0);
    OK(F(vclp_fn_deadband_)(-2,2,&out),0);
    OK(F(vclp_fn_safe_div_)(5,-2,2,&out),(T)-2.5);
    OK(F(vclp_fn_wrap_deg_)(180,&out),-180);
    OK(F(vclp_fn_wrap_deg_)(-180,&out),-180);
    OK(F(vclp_fn_wrap_deg_)(-181,&out),179);
    OK(F(vclp_fn_wrap_deg_)(541,&out),-179);
    OK(F(vclp_fn_wrap_rad_)(PI,&out),-PI);
    OK(F(vclp_fn_wrap_rad_)(-PI,&out),-PI);
    OK(F(vclp_fn_wrap_rad_)(2*PI,&out),0);
    OK(F(vclp_fn_gain_offset_)(100,(T)1.25,-2,&out),123);
    /* By-value scalar inputs may originate from the output object. */
    out=4; OK(F(vclp_fn_gain_offset_)(out,2,1,&out),9);
    return 0;
}
static int F(errors_)(void) {
    T out=0;
    ERR(F(vclp_fn_clamp_)(0,2,1,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_lerp_)(1,2,-1,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_bilerp_)(1,2,3,4,0,2,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_normalize_)(-1,0,1,VCLP_FN_REJECT,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_normalize_)(2,0,1,VCLP_FN_REJECT,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_normalize_)(0,0,0,VCLP_FN_CLAMP,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_map_)(0,2,1,0,1,VCLP_FN_CLAMP,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_map_)(0,0,1,0,1,5,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_deadband_)(1,-1,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_safe_div_)(1,0,0,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_safe_div_)(1,(T)-0.0,0,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_safe_div_)(1,(T)0.25,1,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_safe_div_)(1,1,-1,&out),VCLP_FN_DOMAIN);
    ERR(F(vclp_fn_safe_div_)(MAX,(T)0.5,0,&out),VCLP_FN_OVERFLOW);
    ERR(F(vclp_fn_gain_offset_)(MAX,2,-MAX,&out),VCLP_FN_OVERFLOW);
    ERR(F(vclp_fn_gain_offset_)(MAX,1,MAX,&out),VCLP_FN_OVERFLOW);
    for(int k=0;k<3;++k) {
        T v=k==0?(T)NAN:(k==1?(T)INFINITY:(T)-INFINITY);
        ERR(F(vclp_fn_clamp_)(v,0,1,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_clamp_)(0,v,1,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_clamp_)(0,0,v,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_lerp_)(v,1,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_lerp_)(0,v,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_lerp_)(0,1,v,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_bilerp_)(v,1,2,3,0,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_bilerp_)(0,v,2,3,0,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_bilerp_)(0,1,v,3,0,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_bilerp_)(0,1,2,v,0,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_bilerp_)(0,1,2,3,v,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_bilerp_)(0,1,2,3,0,v,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_normalize_)(v,0,1,VCLP_FN_CLAMP,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_normalize_)(0,v,1,VCLP_FN_CLAMP,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_normalize_)(0,0,v,VCLP_FN_CLAMP,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_map_)(v,0,1,0,1,VCLP_FN_CLAMP,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_map_)(0,v,1,0,1,VCLP_FN_CLAMP,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_map_)(0,0,v,0,1,VCLP_FN_CLAMP,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_map_)(0,0,1,v,1,VCLP_FN_CLAMP,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_map_)(0,0,1,0,v,VCLP_FN_CLAMP,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_deadband_)(v,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_deadband_)(0,v,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_safe_div_)(v,1,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_safe_div_)(1,v,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_safe_div_)(1,1,v,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_wrap_rad_)(v,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_wrap_deg_)(v,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_gain_offset_)(v,0,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_gain_offset_)(0,v,0,&out),VCLP_FN_NONFINITE);
        ERR(F(vclp_fn_gain_offset_)(0,0,v,&out),VCLP_FN_NONFINITE);
    }
    CHECK(F(vclp_fn_clamp_)(0,0,1,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_lerp_)(0,1,0,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_bilerp_)(0,1,2,3,0,0,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_normalize_)(0,0,1,0,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_map_)(0,0,1,0,1,0,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_deadband_)(0,0,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_safe_div_)(0,1,0,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_wrap_rad_)(0,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_wrap_deg_)(0,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_gain_offset_)(0,0,0,NULL)==VCLP_FN_INVALID_ARGUMENT);
    return 0;
}
static int F(hyst_)(void) {
    H a={0}, b={0}; uint32_t v=99;
    CHECK(F(vclp_fn_hysteresis_step_)(&a,0,&v)==VCLP_FN_NOT_INITIALIZED && v==99);
    CHECK(F(vclp_fn_hysteresis_reset_)(&a,1)==VCLP_FN_NOT_INITIALIZED);
    CHECK(F(vclp_fn_hysteresis_init_)(&a,2,1,0)==VCLP_FN_DOMAIN && a.initialized==0);
    CHECK(F(vclp_fn_hysteresis_init_)(&a,1,1,0)==VCLP_FN_DOMAIN);
    CHECK(F(vclp_fn_hysteresis_init_)(&a,0,1,2)==VCLP_FN_DOMAIN);
    CHECK(F(vclp_fn_hysteresis_init_)(&a,(T)NAN,1,0)==VCLP_FN_NONFINITE);
    CHECK(F(vclp_fn_hysteresis_init_)(&a,0,(T)INFINITY,0)==VCLP_FN_NONFINITE);
    CHECK(F(vclp_fn_hysteresis_init_)(NULL,0,1,0)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_hysteresis_init_)(&a,2,4,0)==VCLP_FN_OK);
    CHECK(F(vclp_fn_hysteresis_init_)(&b,2,4,1)==VCLP_FN_OK);
    const T input[]={3,4,3,2,3,5,1,3}; const uint32_t expected[]={0,1,1,0,0,1,0,0};
    for(size_t i=0;i<sizeof(input)/sizeof(input[0]);++i) {
        CHECK(F(vclp_fn_hysteresis_step_)(&a,input[i],&v)==VCLP_FN_OK && v==expected[i]);
    }
    CHECK(b.value==1 && a.value==0);
    CHECK(F(vclp_fn_hysteresis_step_)(&b,3,&v)==VCLP_FN_OK && v==1);
    v=99;
    CHECK(F(vclp_fn_hysteresis_step_)(&a,(T)NAN,&v)==VCLP_FN_NONFINITE && v==99 && a.value==0);
    CHECK(F(vclp_fn_hysteresis_step_)(&a,(T)INFINITY,&v)==VCLP_FN_NONFINITE && v==99 && a.value==0);
    CHECK(F(vclp_fn_hysteresis_step_)(&a,5,&a.value)==VCLP_FN_INVALID_ARGUMENT && a.value==0);
    CHECK(F(vclp_fn_hysteresis_step_)(&a,5,&a.initialized)==VCLP_FN_INVALID_ARGUMENT && a.initialized==1);
    CHECK(F(vclp_fn_hysteresis_step_)(&a,5,NULL)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_hysteresis_step_)(NULL,5,&v)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_hysteresis_reset_)(&a,2)==VCLP_FN_DOMAIN && a.value==0);
    CHECK(F(vclp_fn_hysteresis_reset_)(NULL,0)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(F(vclp_fn_hysteresis_reset_)(&a,1)==VCLP_FN_OK && a.value==1 && a.lower==2 && a.upper==4);
    CHECK(F(vclp_fn_hysteresis_init_)(&a,9,8,0)==VCLP_FN_DOMAIN && a.value==1 && a.lower==2 && a.upper==4);
    CHECK(F(vclp_fn_hysteresis_init_)(&a,8,9,0)==VCLP_FN_OK && a.lower==8 && a.upper==9 && a.value==0);
    a.initialized=2; CHECK(F(vclp_fn_hysteresis_step_)(&a,5,&v)==VCLP_FN_DOMAIN && v==99);
    a.initialized=1; a.upper=(T)NAN; CHECK(F(vclp_fn_hysteresis_step_)(&a,5,&v)==VCLP_FN_NONFINITE && v==99);
    return 0;
}
static int F(extremes_)(void) {
    T out=0;
    OK(F(vclp_fn_lerp_)(-MAX,MAX,(T)0.5,&out),0);
    OK(F(vclp_fn_lerp_)(MAX,MAX,(T)0.5,&out),MAX);
    OK(F(vclp_fn_lerp_)(MAX,-MAX,1,&out),-MAX);
    OK(F(vclp_fn_bilerp_)(-MAX,MAX,MAX,-MAX,(T)0.5,(T)0.5,&out),0);
    OK(F(vclp_fn_normalize_)(0,-MAX,MAX,VCLP_FN_REJECT,&out),(T)0.5);
    OK(F(vclp_fn_normalize_)(MAX,-MAX,MAX,VCLP_FN_REJECT,&out),1);
    OK(F(vclp_fn_normalize_)(-MAX,-MAX,MAX,VCLP_FN_REJECT,&out),0);
    OK(F(vclp_fn_map_)(0,-MAX,MAX,-MAX,MAX,VCLP_FN_REJECT,&out),0);
    OK(F(vclp_fn_normalize_)(TRUE_MIN,0,2*TRUE_MIN,VCLP_FN_REJECT,&out),(T)0.5);
    OK(F(vclp_fn_safe_div_)(TRUE_MIN,TRUE_MIN,0,&out),1);
    OK(F(vclp_fn_safe_div_)(MIN,2,0,&out),MIN/2);
    OK(F(vclp_fn_safe_div_)(TRUE_MIN,2,0,&out),0);
    OK(F(vclp_fn_gain_offset_)(MAX,0,1,&out),1);
    /* If multiply-add contracts, this would be nonzero. */
    T eps=NEXT((T)1,(T)2)-(T)1;
    OK(F(vclp_fn_gain_offset_)((T)1+eps,(T)1-eps,-1,&out),0);
    /* Scaled denominator is rounded, so a one-ULP envelope is appropriate. */
    T ratio=(T)2/(T)3;
    CHECK(F(vclp_fn_normalize_)(0,-MAX,MAX/(T)2,VCLP_FN_REJECT,&out)==VCLP_FN_OK);
    CHECK(out>=NEXT(ratio,(T)0) && out<=NEXT(ratio,(T)1));
    OK(F(vclp_fn_wrap_rad_)((T)-0.0,&out),0); CHECK(!signbit(out));
    OK(F(vclp_fn_wrap_deg_)((T)-0.0,&out),0); CHECK(!signbit(out));
    CHECK(F(vclp_fn_wrap_rad_)(MAX,&out)==VCLP_FN_OK && out>=-PI && out<PI);
    CHECK(F(vclp_fn_wrap_rad_)(NEXT(PI,0),&out)==VCLP_FN_OK && out==NEXT(PI,0));
    CHECK(F(vclp_fn_wrap_rad_)(NEXT(-PI,-MAX),&out)==VCLP_FN_OK && out>=-PI && out<PI);
    return 0;
}
#undef H
#undef F
