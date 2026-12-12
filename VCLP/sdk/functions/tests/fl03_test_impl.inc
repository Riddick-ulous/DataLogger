#define F0(n,s) vclp_fn_##n##_##s
#define F1(n,s) F0(n,s)
#define F(n) F1(n,S)
#define TYPE(n) CAT(F(n),_t)
#define C(x) ((T)(x))
#define NEAR(a,b) CHECK(fabs((double)(a)-(double)(b))<=EPS*fmax(1.0,fabs((double)(b))))
#define ERR_ATOM(obj,call,code) do { unsigned char old_[sizeof(obj)]; memcpy(old_,&(obj),sizeof(obj)); CHECK((call)==(code)); CHECK(memcmp(old_,&(obj),sizeof(obj))==0); } while(0)
static int CAT(scalar_,S)(void) {
    T out=99,a=0,p=0; TYPE(smooth) s={0},other={0};
    CHECK(F(smooth_step)(&s,1,&out)==VCLP_FN_NOT_INITIALIZED && out==99);
    CHECK(F(pt1_alpha)(0,1,&a)==VCLP_FN_DOMAIN && a==0);
    CHECK(F(pt1_alpha)(1,(T)NAN,&a)==VCLP_FN_NONFINITE && a==0);
    CHECK(F(pt1_alpha)(MAXVAL,TINY,&a)==VCLP_FN_DOMAIN && a==0);
    OK(F(pt1_alpha)(2,C(0.5),&a)); NEAR(a,-expm1(-0.25));
    OK(F(smooth_init)(&s,a,0)); OK(F(smooth_init)(&other,C(0.5),10));
    OK(F(smooth_step)(&s,1,&out)); NEAR(out,a); CHECK(other.y==10);
    ERR_ATOM(s,F(smooth_reconfigure)(&s,0),VCLP_FN_DOMAIN);
    ERR_ATOM(s,F(smooth_init)(&s,C(0.5),C(INFINITY)),VCLP_FN_NONFINITE);
    out=99; ERR_ATOM(s,F(smooth_step)(&s,C(NAN),&out),VCLP_FN_NONFINITE); CHECK(out==99);
    ERR_ATOM(s,F(smooth_step)(&s,1,&s.y),VCLP_FN_INVALID_ARGUMENT);
    OK(F(smooth_reconfigure)(&s,C(0.5))); NEAR(s.y,a);
    OK(F(smooth_reset)(&s,-MAXVAL)); OK(F(smooth_step)(&s,MAXVAL,&out)); CHECK(out==0);
    OK(F(complementary_step)(&s,10,14,&out)); CHECK(out==12);
    OK(F(smooth_reconfigure)(&s,1)); OK(F(smooth_step)(&s,5,&out)); CHECK(out==5);
    TYPE(highpass) hp={0}; OK(F(highpass_pole)(2,C(0.5),&p)); NEAR(p,exp(-0.25));
    CHECK(F(highpass_pole)(MAXVAL,TINY,&a)==VCLP_FN_DOMAIN);
    OK(F(highpass_init)(&hp,p,0,0)); OK(F(highpass_step)(&hp,1,&out)); NEAR(out,p);
    OK(F(highpass_step)(&hp,1,&out)); NEAR(out,p*p);
    OK(F(highpass_reconfigure)(&hp,C(0.5))); NEAR(hp.y,p*p);
    OK(F(highpass_reset)(&hp,-MAXVAL,0)); out=99;
    ERR_ATOM(hp,F(highpass_step)(&hp,MAXVAL,&out),VCLP_FN_OVERFLOW); CHECK(out==99);
    ERR_ATOM(hp,F(highpass_reconfigure)(&hp,1),VCLP_FN_DOMAIN);
    TYPE(rate) r={0}; OK(F(rate_init)(&r,2,4,C(0.5),0));
    OK(F(rate_step)(&r,10,&out)); CHECK(out==1); OK(F(rate_step)(&r,-10,&out)); CHECK(out==-1);
    ERR_ATOM(r,F(rate_reconfigure)(&r,-1,2,1),VCLP_FN_DOMAIN);
    ERR_ATOM(r,F(rate_reconfigure)(&r,MAXVAL,2,2),VCLP_FN_OVERFLOW);
    OK(F(rate_reconfigure)(&r,0,2,1)); OK(F(rate_step)(&r,20,&out)); CHECK(out==-1);
    OK(F(rate_reset)(&r,MAXVAL)); OK(F(rate_step)(&r,-MAXVAL,&out)); CHECK(isfinite(out));
    TYPE(integrator) in={0};
    for(uint32_t m=0;m<3;++m) {
        OK(F(integrator_init)(&in,C(0.5),m,0,2)); OK(F(integrator_step)(&in,4,&out)); CHECK(out==(m==0?C(1):(m==1?C(2):C(1.5))));
        T saved=in.sum; OK(F(integrator_reconfigure)(&in,1,VCLP_FN_INTEGRATE_BACKWARD)); CHECK(in.sum==saved && in.previous==4);
        OK(F(integrator_reset)(&in,MAXVAL,0)); out=99;
        ERR_ATOM(in,F(integrator_step)(&in,MAXVAL,&out),VCLP_FN_OVERFLOW); CHECK(out==99);
    }
    ERR_ATOM(in,F(integrator_reconfigure)(&in,1,3),VCLP_FN_DOMAIN);
    TYPE(diff) d={0}; OK(F(diff_init)(&d,C(0.25),1,0,0));
    OK(F(diff_step)(&d,2,&out)); CHECK(out==8); OK(F(diff_step)(&d,2,&out)); CHECK(out==0);
    OK(F(diff_reconfigure)(&d,C(0.5),C(0.5))); OK(F(diff_step)(&d,4,&out)); CHECK(out==2);
    OK(F(diff_reset)(&d,-MAXVAL,0)); out=99; ERR_ATOM(d,F(diff_step)(&d,MAXVAL,&out),VCLP_FN_OVERFLOW); CHECK(out==99);
    ERR_ATOM(d,F(diff_reconfigure)(&d,TINY,1),VCLP_FN_OVERFLOW);
    TYPE(leaky) l={0}; OK(F(leaky_init)(&l,2,C(0.5),0)); OK(F(leaky_step)(&l,3,&out)); NEAR(out,6*(-expm1(-0.25)));
    OK(F(leaky_reconfigure)(&l,1,C(0.25))); OK(F(leaky_reset)(&l,MAXVAL));
    OK(F(leaky_reconfigure)(&l,1,MAXVAL)); OK(F(leaky_step)(&l,1,&out)); CHECK(out==1);
    out=99; ERR_ATOM(l,F(leaky_step)(&l,C(-INFINITY),&out),VCLP_FN_NONFINITE); CHECK(out==99);
    return 0;
}
static int CAT(iir_,S)(void) {
    TYPE(sos_coeff) c={C(1),0,0,0,0}, bad={1,0,0,2,1}; TYPE(biquad) b={0}; T out=99;
    CHECK(F(sos_validate)(&bad)==VCLP_FN_DOMAIN); bad.a1=-1; bad.a2=0;
    CHECK(F(sos_validate)(&bad)==VCLP_FN_DOMAIN); bad.a1=C(NAN); CHECK(F(sos_validate)(&bad)==VCLP_FN_NONFINITE);
    OK(F(biquad_init)(&b,&c,0,0)); OK(F(biquad_step)(&b,5,&out)); CHECK(out==5);
    OK(F(biquad_reset)(&b,2,3)); OK(F(biquad_step)(&b,5,&out)); CHECK(out==7 && b.z1==3 && b.z2==0);
    ERR_ATOM(b,F(biquad_reconfigure)(&b,&bad),VCLP_FN_NONFINITE);
    ERR_ATOM(b,F(biquad_reconfigure)(&b,&b.c),VCLP_FN_INVALID_ARGUMENT);
    c.b0=MAXVAL; OK(F(biquad_reconfigure)(&b,&c)); out=99;
    ERR_ATOM(b,F(biquad_step)(&b,2,&out),VCLP_FN_OVERFLOW); CHECK(out==99);
    ERR_ATOM(b,F(biquad_step)(&b,1,&b.z1),VCLP_FN_INVALID_ARGUMENT);
    ERR_ATOM(c,F(sos_design)(0,1000,500,1,&c),VCLP_FN_DOMAIN);
    ERR_ATOM(c,F(sos_design)(1,1000,NEXT(C(500),C(0)),1,&c),VCLP_FN_DOMAIN);
    ERR_ATOM(c,F(sos_design)(0,1000,TINY,1,&c),VCLP_FN_DOMAIN);
    ERR_ATOM(c,F(sos_design)(2,1000,100,C(INFINITY),&c),VCLP_FN_NONFINITE);
    OK(F(sos_design)(0,1000,490,C(0.7071067811865476),&c)); OK(F(sos_validate)(&c));
    OK(F(pt2_design)(1000,100,C(0.7),&c));
    TYPE(sos_coeff) cs[VCLP_FN_SOS_MAX_SECTIONS]={0};
    OK(F(butterworth)(0,2000,300,16,cs,16));
    ERR_ATOM(cs,F(butterworth)(0,2000,300,16,cs,7),VCLP_FN_DOMAIN);
    ERR_ATOM(cs,F(butterworth)(0,2000,TINY,16,cs,16),VCLP_FN_DOMAIN);
    TYPE(cascade) z={0}; OK(F(cascade_init)(&z,cs,8));
    for(int i=0;i<1000;++i) { OK(F(cascade_step)(&z,1,&out)); } NEAR(out,1);
    ERR_ATOM(z,F(cascade_reconfigure)(&z,cs,7),VCLP_FN_DOMAIN);
    OK(F(cascade_reset)(&z)); CHECK(z.section[7].z1==0);
    for(uint32_t i=0;i<VCLP_FN_SOS_MAX_SECTIONS;++i) cs[i]=(TYPE(sos_coeff)){1,0,0,0,0};
    cs[0].b1=1; cs[15].b0=MAXVAL; OK(F(cascade_init)(&z,cs,16)); out=99;
    ERR_ATOM(z,F(cascade_step)(&z,2,&out),VCLP_FN_OVERFLOW); CHECK(out==99);
    ERR_ATOM(z,F(cascade_step)(&z,C(NAN),&out),VCLP_FN_NONFINITE); CHECK(out==99);
    cs[15].b0=1; OK(F(cascade_reconfigure)(&z,cs,16)); OK(F(cascade_step)(&z,2,&out)); CHECK(out==2);
    OK(F(cascade_step)(&z,2,&out)); CHECK(out==4);
    return 0;
}
static int CAT(fir_,S)(void) {
    T w[2*VCLP_FN_FIR_MAX_TAPS]={0},c[VCLP_FN_FIR_MAX_TAPS]={0}, out=99;
    TYPE(fir) s={0}; c[0]=C(0.5); c[1]=C(0.25); c[2]=C(0.25);
    ERR_ATOM(s,F(fir_init)(&s,c,3,w,5,0),VCLP_FN_DOMAIN);
    ERR_ATOM(w,F(fir_init)(&s,w,3,w,6,0),VCLP_FN_INVALID_ARGUMENT);
    OK(F(fir_init)(&s,c,3,w,6,0)); OK(F(fir_step)(&s,1,&out)); CHECK(out==C(0.5));
    OK(F(fir_step)(&s,0,&out)); CHECK(out==C(0.25)); OK(F(fir_step)(&s,0,&out)); CHECK(out==C(0.25));
    OK(F(fir_step)(&s,0,&out)); CHECK(out==0);
    OK(F(fir_reset)(&s,2)); OK(F(fir_step)(&s,2,&out)); CHECK(out==2);
    c[0]=1; c[1]=0; c[2]=0; OK(F(fir_reconfigure)(&s,c,3)); OK(F(fir_step)(&s,5,&out)); CHECK(out==5);
    c[1]=C(NAN); ERR_ATOM(w,F(fir_reconfigure)(&s,c,3),VCLP_FN_NONFINITE); c[1]=0;
    ERR_ATOM(w,F(fir_step)(&s,1,w+4),VCLP_FN_INVALID_ARGUMENT);
    c[0]=MAXVAL; OK(F(fir_reconfigure)(&s,c,3)); out=99;
    ERR_ATOM(s,F(fir_step)(&s,2,&out),VCLP_FN_OVERFLOW); CHECK(out==99);
    ERR_ATOM(w,F(fir_step)(&s,2,&out),VCLP_FN_OVERFLOW);
    /* Overflow at a late tap, not just at the first product. */
    c[0]=0; c[2]=MAXVAL; OK(F(fir_reconfigure)(&s,c,3));
    ERR_ATOM(w,F(fir_step)(&s,0,&out),VCLP_FN_OVERFLOW); CHECK(out==99);
    for(uint32_t i=0;i<VCLP_FN_FIR_MAX_TAPS;++i) c[i]=C(1.0/VCLP_FN_FIR_MAX_TAPS);
    OK(F(fir_init)(&s,c,VCLP_FN_FIR_MAX_TAPS,w,2*VCLP_FN_FIR_MAX_TAPS,1));
    for(int i=0;i<5;++i) { OK(F(fir_step)(&s,1,&out)); CHECK(out==1); }
    OK(F(fir_init)(&s,c,1,w,2,0)); OK(F(fir_step)(&s,1024,&out)); CHECK(out==1);
    return 0;
}
static int CAT(long_,S)(void) {
    TYPE(integrator) in={0}; TYPE(smooth) s={0}; TYPE(leaky) l={0}; TYPE(biquad) b={0}; TYPE(sos_coeff) c; T a,out;
    OK(F(integrator_init)(&in,C(0.001),VCLP_FN_INTEGRATE_BACKWARD,0,0));
    OK(F(pt1_alpha)(C(0.1),C(0.001),&a)); OK(F(smooth_init)(&s,a,0));
    OK(F(leaky_init)(&l,C(0.1),C(0.001),0));
    OK(F(sos_design)(0,1000,30,C(0.7071067811865476),&c)); OK(F(biquad_init)(&b,&c,0,0));
    for(int i=0;i<1000000;++i) {
        OK(F(integrator_step)(&in,1,&out)); OK(F(smooth_step)(&s,1,&out)); OK(F(leaky_step)(&l,1,&out)); OK(F(biquad_step)(&b,1,&out));
    }
    NEAR(in.sum,1000); NEAR(s.y,1); NEAR(l.y,0.1); NEAR(out,1);
    return 0;
}
/* Text probe: single stream per process, supplied coefficients are printed in
 * native precision so Python can independently check their transfer function. */
static int CAT(probe_,S)(void) {
    char mode[32]; unsigned n; T fs,fc,q; unsigned kind,order; T out=0;
    TYPE(sos_coeff) c[VCLP_FN_SOS_MAX_SECTIONS]; TYPE(cascade) cas={0}; TYPE(biquad) b={0}; TYPE(smooth) s={0}; TYPE(highpass) hp={0};
    TYPE(rate) r={0}; TYPE(integrator) in={0}; TYPE(diff) d={0}; TYPE(leaky) l={0}; TYPE(fir) fir={0}; T w[2*VCLP_FN_FIR_MAX_TAPS],taps[VCLP_FN_FIR_MAX_TAPS];
    CHECK(scanf("%31s %u",mode,&n)==2 && n<=200000u);
    if(!strcmp(mode,"sos")||!strcmp(mode,"butter")||!strcmp(mode,"pt2")) {
        CHECK(scanf("%u " SCAN " " SCAN " " SCAN " %u",&kind,&fs,&fc,&q,&order)==5);
        unsigned count=1;
        if(!strcmp(mode,"sos")) OK(F(sos_design)(kind,fs,fc,q,c));
        else if(!strcmp(mode,"pt2")) OK(F(pt2_design)(fs,fc,q,c));
        else { OK(F(butterworth)(kind,fs,fc,order,c,VCLP_FN_SOS_MAX_SECTIONS)); count=(order+1)/2; }
        printf("%u\n",count);
        for(unsigned i=0;i<count;++i) printf("%.17g %.17g %.17g %.17g %.17g\n",(double)c[i].b0,(double)c[i].b1,(double)c[i].b2,(double)c[i].a1,(double)c[i].a2);
        if(count==1) OK(F(biquad_init)(&b,c,0,0)); else OK(F(cascade_init)(&cas,c,count));
    } else if(!strcmp(mode,"fir")) {
        CHECK(scanf("%u",&order)==1 && order>0 && order<=VCLP_FN_FIR_MAX_TAPS);
        for(unsigned i=0;i<order;++i) CHECK(scanf(SCAN,&taps[i])==1);
        OK(F(fir_init)(&fir,taps,order,w,2*order,0)); puts("0");
    } else {
        T a,dt,tau; CHECK(scanf(SCAN " " SCAN " %u",&tau,&dt,&kind)==3);
        if(!strcmp(mode,"pt1")) { OK(F(pt1_alpha)(tau,dt,&a)); OK(F(smooth_init)(&s,a,0)); }
        else if(!strcmp(mode,"hp")) { OK(F(highpass_pole)(tau,dt,&a)); OK(F(highpass_init)(&hp,a,0,0)); }
        else if(!strcmp(mode,"smooth")) OK(F(smooth_init)(&s,tau,0));
        else if(!strcmp(mode,"rate")) OK(F(rate_init)(&r,tau,C(kind),dt,0));
        else if(!strcmp(mode,"integrator")) OK(F(integrator_init)(&in,dt,kind,0,0));
        else if(!strcmp(mode,"diff")) OK(F(diff_init)(&d,dt,tau,0,0));
        else if(!strcmp(mode,"leaky")) OK(F(leaky_init)(&l,tau,dt,0));
        else if(!strcmp(mode,"complement")) OK(F(smooth_init)(&s,tau,0));
        else return 2;
        puts("0");
    }
    for(unsigned i=0;i<n;++i) {
        T x; CHECK(scanf(SCAN,&x)==1); vclp_fn_status_t rc;
        if(b.initialized) rc=F(biquad_step)(&b,x,&out);
        else if(cas.initialized) rc=F(cascade_step)(&cas,x,&out);
        else if(fir.initialized) rc=F(fir_step)(&fir,x,&out);
        else if(hp.initialized) rc=F(highpass_step)(&hp,x,&out);
        else if(r.initialized) rc=F(rate_step)(&r,x,&out);
        else if(in.initialized) rc=F(integrator_step)(&in,x,&out);
        else if(d.initialized) rc=F(diff_step)(&d,x,&out);
        else if(l.initialized) rc=F(leaky_step)(&l,x,&out);
        else if(!strcmp(mode,"complement")) { T m; CHECK(scanf(SCAN,&m)==1); rc=F(complementary_step)(&s,x,m,&out); }
        else rc=F(smooth_step)(&s,x,&out);
        CHECK(rc==VCLP_FN_OK); printf("%.17g\n",(double)out);
    }
    return 0;
}
#undef ERR_ATOM
#undef NEAR
#undef C
#undef TYPE
#undef F
#undef F1
#undef F0
