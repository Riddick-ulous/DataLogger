static CFG F(base_)(void) {
    CFG c={0}; c.dt=(T)0.1; c.beta=1; c.u_min=-3; c.u_max=5; c.i_min=-10; c.i_max=10;
    c.method=VCLP_FN_CONTROL_BACKWARD; return c;
}
static int F(near_)(T a,double b) { return fabs((double)a-b)<=EPS*(1+fabs(b)); }
static int F(modes_)(void) {
    CFG c=F(base_)(); PREP p={0}; STATE s={0},t={0}; INPUT in={0}; OUTPUT o={0};
    c.kp=2; REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0);
    REQUIRE(F(vclp_fn_pid_init_)(&s,&p,0,0,0,0)==0);
    in.setpoint=1; in.feedforward=1;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.raw==3 && o.i==0 && o.d==0 && o.sequence==0);
    c.kp=0; c.kd=2; c.derivative_tau=0; REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0);
    REQUIRE(F(vclp_fn_pid_init_)(&s,&p,0,0,0,0)==0);
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.d==0); /* no setpoint kick */
    in.measurement=(T)0.2;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && F(near_)(o.d,-4));
    c.gamma=1; c.derivative_tau=(T)0.2;
    REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0 && F(vclp_fn_pid_init_)(&s,&p,0,0,0,0)==0);
    in=(INPUT){0}; in.setpoint=1;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && F(near_)(o.d,20*(-expm1(-0.5))));
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && F(near_)(o.d,20*(-expm1(-0.5))*exp(-0.5)));
    in.mode=VCLP_FN_CONTROL_MANUAL;in.manual=2;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.limited==2 && o.i==0 && !o.matched);
    c.gamma=0; c.kp=1; c.ki=2; c.kd=0; in=(INPUT){0}; in.setpoint=1;
    for(uint32_t m=0;m<3;++m) {
        c.method=m; REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0);
        REQUIRE(F(vclp_fn_pid_init_)(&s,&p,0,0,0,0)==0);
        REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && F(near_)(o.i,m==0?0:m==1?0.2:0.1));
    }
    REQUIRE(F(vclp_fn_pid_init_)(&s,&p,1,0,0,0)==0);
    REQUIRE(F(vclp_fn_pid_init_)(&t,&p,1,0,0,0)==0);
    in.mode=VCLP_FN_CONTROL_MANUAL; in.manual=3;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.raw==3 && o.i==2 && o.matched);
    in.mode=VCLP_FN_CONTROL_AUTO; in.external_valid=1; in.realized_previous=2; in.realized_sequence=0;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.raw==2 && o.i==1 && o.matched && o.tracking);
    REQUIRE(t.next_sequence==0 && t.integral==0);
    in.external_valid=0; c.kp=2;
    REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0);
    REQUIRE(F(vclp_fn_pid_reconfigure_)(&s,&p,VCLP_FN_CONTROL_TRACK_NEXT)==0);
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.raw==2 && o.i==0 && o.matched);
    c.u_max=1; REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0);
    REQUIRE(F(vclp_fn_pid_reconfigure_)(&s,&p,VCLP_FN_CONTROL_TRACK_NEXT)==0);
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.limited==1 && !o.matched && o.tracking);
    REQUIRE(F(vclp_fn_pid_reset_)(&s,1,0,0,0)==0 && s.next_sequence==0);
    c.ki=0;c.kd=0; c.i_min=1;c.i_max=2;
    REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0 && F(vclp_fn_pid_reconfigure_)(&s,&p,0)==0);
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.i==0 && o.d==0);
    c.ki=1; REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0);
    REQUIRE(F(vclp_fn_pid_reconfigure_)(&s,&p,0)==VCLP_FN_DOMAIN);
    REQUIRE(F(vclp_fn_pid_reconfigure_)(&s,&p,1)==0 && s.integral==1);
    return 0;
}
static int F(limits_)(void) {
    CFG c=F(base_)(); PREP p={0}; STATE s={0}; INPUT in={0}; OUTPUT o={0};
    c.kp=4; c.ki=1; c.anti_windup=VCLP_FN_AW_CONDITIONAL;
    REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0 && F(vclp_fn_pid_init_)(&s,&p,0,0,0,0)==0);
    in.setpoint=2;
    for(int k=0;k<100;k++) REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.limited==5 && o.i==0);
    in.setpoint=-2;
    for(int k=0;k<100;k++) REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.limited==-3 && o.i==0);
    in.setpoint=(T)0.5;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && F(near_)(o.i,0.05));
    in.external_valid=1; in.realized_sequence=o.sequence; in.realized_previous=0;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && F(near_)(o.i,0.05));
    /* Crossing a limit from inside must not freeze an I-only controller. */
    in.external_valid=0; c.kp=0; c.ki=100;
    REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0 && F(vclp_fn_pid_init_)(&s,&p,0,0,0,0)==0);
    in.setpoint=1;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.i==5 && o.limited==5);
    in.setpoint=-2;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && o.i==-3 && o.limited==-3);
    c.kp=4; c.ki=1; c.anti_windup=VCLP_FN_AW_BACK_CALCULATION; c.kaw=5;
    REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0 && F(vclp_fn_pid_init_)(&s,&p,0,0,0,0)==0);
    in.setpoint=2;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && F(near_)(o.i,0.2));
    in.external_valid=1; in.realized_sequence=0; in.realized_previous=1;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0 && F(near_)(o.i,-3.2));
    c.i_min=-1;c.i_max=1; REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0);
    REQUIRE(F(vclp_fn_pid_reconfigure_)(&s,&p,VCLP_FN_CONTROL_PRESERVE)==VCLP_FN_DOMAIN);
    REQUIRE(F(vclp_fn_pid_reconfigure_)(&s,&p,VCLP_FN_CONTROL_TRACK_NEXT)==0 && s.integral==-1);
    return 0;
}
static int F(errors_)(void) {
    CFG c=F(base_)(); PREP p={0},bad; STATE s={0},copy; INPUT in={0}; OUTPUT o={0},oo;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==VCLP_FN_NOT_INITIALIZED);
    c.kp=2;c.ki=1;c.kd=1;c.derivative_tau=(T)0.2;
    REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0);
    memcpy(&bad,&p,sizeof(p)); c.dt=0;
    REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==VCLP_FN_DOMAIN && memcmp(&bad,&p,sizeof(p))==0);
    c.dt=(T)0.1;c.kp=(T)NAN;
    REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==VCLP_FN_NONFINITE && memcmp(&bad,&p,sizeof(p))==0);
    REQUIRE(F(vclp_fn_pid_init_)(&s,&p,0,0,0,0)==0);
    memcpy(&copy,&s,sizeof(s)); memset(&o,0x33,sizeof(o)); memcpy(&oo,&o,sizeof(o));
#define ATOM(code) REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==(code) && !memcmp(&s,&copy,sizeof(s)) && !memcmp(&o,&oo,sizeof(o)))
    in.setpoint=(T)NAN; ATOM(VCLP_FN_NONFINITE);
    in.setpoint=0;in.measurement=(T)INFINITY; ATOM(VCLP_FN_NONFINITE);
    in.measurement=0;in.manual=(T)-INFINITY; ATOM(VCLP_FN_NONFINITE);
    in.manual=0;in.external_valid=1; ATOM(VCLP_FN_DOMAIN);
    in.external_valid=0;in.mode=9; ATOM(VCLP_FN_DOMAIN);
    in.mode=0;in.setpoint=MAX; ATOM(VCLP_FN_OVERFLOW);
    in.setpoint=0;
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,(OUTPUT *)(void *)&s)==VCLP_FN_INVALID_ARGUMENT && !memcmp(&s,&copy,sizeof(s)));
    REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0);
    memcpy(&copy,&s,sizeof(s));memcpy(&oo,&o,sizeof(o));
    in.external_valid=1;in.realized_sequence=1; ATOM(VCLP_FN_DOMAIN);
    in.external_valid=0;
    REQUIRE(F(vclp_fn_pid_reset_)(&s,0,0,MAX,0)==VCLP_FN_DOMAIN && !memcmp(&s,&copy,sizeof(s)));
    bad.c.dt=(T)0.2; REQUIRE(F(vclp_fn_pid_reconfigure_)(&s,&bad,0)==VCLP_FN_DOMAIN && !memcmp(&s,&copy,sizeof(s)));
    s.next_sequence=UINT64_MAX; memcpy(&copy,&s,sizeof(s)); ATOM(VCLP_FN_OVERFLOW);
#undef ATOM
    return 0;
}
static int F(long_)(void) {
    CFG c=F(base_)(); PREP p={0}; STATE s={0}; INPUT in={0}; OUTPUT o={0};
    c.dt=(T)0.001;c.ki=(T)0.001;c.u_max=100;c.i_max=100;
    REQUIRE(F(vclp_fn_pid_prepare_)(&c,&p)==0 && F(vclp_fn_pid_init_)(&s,&p,1,0,1,0)==0);
    in.setpoint=1;
    for(int k=0;k<1000000;k++) REQUIRE(F(vclp_fn_pid_step_)(&s,&in,&o)==0);
    REQUIRE(F(near_)(o.i,2) && o.sequence==999999u);
    return 0;
}
/* Interactive reference probe: one line per operation, one flushed response. */
static int F(probe_)(void) {
    STATE s={0}; PREP p={0}; char cmd; double a[12]; unsigned m,aw; unsigned long long seq;
    while(scanf(" %c",&cmd)==1) {
        int rc;
        if(cmd=='c') {
            for(int j=0;j<12;j++) if(scanf("%lf",&a[j])!=1)return 2;
            if(scanf("%u%u",&m,&aw)!=2)return 2;
            CFG c={(T)a[0],(T)a[1],(T)a[2],(T)a[3],(T)a[4],(T)a[5],(T)a[6],(T)a[7],(T)a[8],(T)a[9],(T)a[10],(T)a[11],m,aw};
            rc=F(vclp_fn_pid_prepare_)(&c,&p);
        } else if(cmd=='i'||cmd=='z') {
            for(int j=0;j<4;j++) if(scanf("%lf",&a[j])!=1)return 2;
            rc=cmd=='i'?F(vclp_fn_pid_init_)(&s,&p,(T)a[0],(T)a[1],(T)a[2],(T)a[3]):F(vclp_fn_pid_reset_)(&s,(T)a[0],(T)a[1],(T)a[2],(T)a[3]);
        } else if(cmd=='r') {
            if(scanf("%u",&m)!=1)return 2;
            rc=F(vclp_fn_pid_reconfigure_)(&s,&p,m);
        } else if(cmd=='s') {
            for(int j=0;j<5;j++) if(scanf("%lf",&a[j])!=1)return 2;
            if(scanf("%llu%u%u",&seq,&m,&aw)!=3)return 2;
            INPUT in={(T)a[0],(T)a[1],(T)a[2],(T)a[3],(T)a[4],(uint64_t)seq,m,aw}; OUTPUT o={0};
            rc=F(vclp_fn_pid_step_)(&s,&in,&o);
            printf("%d %.17g %.17g %.17g %.17g %.17g %.17g %.17g %.17g %.17g %llu %u %u\n",rc,(double)o.p,(double)o.i,(double)o.d,(double)o.feedforward,(double)o.model,(double)o.raw,(double)o.limited,(double)o.tracking_target,(double)s.rate,(unsigned long long)o.sequence,o.tracking,o.matched);
            fflush(stdout);continue;
        } else return 2;
        printf("%d\n",rc);fflush(stdout);
    }
    return 0;
}
