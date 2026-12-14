/* One implementation for both arithmetic profiles. Design uses binary64;
 * every sample update, coefficient, delay and accumulator uses T. */
#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define F0(n,s) vclp_fn_##n##_##s
#define F1(n,s) F0(n,s)
#define F(n) F1(n,S)
#define TYPE(n) CAT(F(n),_t)
#define P(n) CAT(n,S)
#define C(x) ((T)(x))
#define OK VCLP_FN_OK
#define INV VCLP_FN_INVALID_ARGUMENT
#define NF VCLP_FN_NONFINITE
#define DOM VCLP_FN_DOMAIN
#define OV VCLP_FN_OVERFLOW
#define INIT() do { if (!s) return INV; } while(0)
#define READY() do { INIT(); vclp_fn_status_t rc_=marker(s->initialized); if(rc_!=OK) return rc_; } while(0)
#define STEP() do { if(!s || !out || overlap(s,sizeof(*s),out,sizeof(*out))) return INV; READY(); } while(0)
#define FIN1(a) do { if(!isfinite(a)) return NF; } while(0)
#define FIN2(a,b) do { if(!isfinite(a)||!isfinite(b)) return NF; } while(0)
#define FIN3(a,b,c) do { if(!isfinite(a)||!isfinite(b)||!isfinite(c)) return NF; } while(0)
#define CHECK1(a) do { if(!isfinite(a)) return OV; } while(0)
#define CHECK2(a,b) do { if(!isfinite(a)||!isfinite(b)) return OV; } while(0)
#define ALPHA(a) do { FIN1(a); if((a)<=C(0)||(a)>C(1)) return DOM; } while(0)
#define POLE(a) do { FIN1(a); if((a)<=C(0)||(a)>=C(1)) return DOM; } while(0)

static T P(blend_)(T a,T b,T t) {
    if(t==C(1)) return b;
    if(t==C(0)||a==b) return a;
    T y;
    if((a<C(0)&&b>C(0))||(a>C(0)&&b<C(0))) y=(C(1)-t)*a+t*b;
    else { T d=b-a; y=t<=C(0.5)?a+t*d:b-(C(1)-t)*d; }
    T lo=a<b?a:b,hi=a>b?a:b;
    return y<lo?lo:(y>hi?hi:y);
}
static vclp_fn_status_t P(time_args_)(T tau,T dt) {
    FIN2(tau,dt); return tau>C(0)&&dt>C(0)?OK:DOM;
}
/* Check before narrowing: C conversion outside finite T range is not used. */
static vclp_fn_status_t P(narrow_)(double x,T *out) {
    if(!isfinite(x)||x> (double)MAXVAL || x< -(double)MAXVAL) return OV;
    *out=(T)x; return OK;
}
vclp_fn_status_t F(pt1_alpha)(T tau,T dt,T *out) {
    if(!out) return INV;
    vclp_fn_status_t rc=P(time_args_)(tau,dt); if(rc) return rc;
    T a=(T)(-expm1(-(double)dt/(double)tau)); ALPHA(a); *out=a; return OK;
}
vclp_fn_status_t F(highpass_pole)(T tau,T dt,T *out) {
    if(!out) return INV;
    vclp_fn_status_t rc=P(time_args_)(tau,dt); if(rc) return rc;
    T p=(T)exp(-(double)dt/(double)tau); POLE(p); *out=p; return OK;
}
vclp_fn_status_t F(smooth_init)(TYPE(smooth)*s,T alpha,T initial) {
    INIT(); FIN2(alpha,initial); ALPHA(alpha); s->alpha=alpha; s->y=initial; s->initialized=1; return OK;
}
vclp_fn_status_t F(smooth_reconfigure)(TYPE(smooth)*s,T alpha) {
    READY(); ALPHA(alpha); s->alpha=alpha; return OK;
}
vclp_fn_status_t F(smooth_reset)(TYPE(smooth)*s,T initial) {
    READY(); FIN1(initial); s->y=initial; return OK;
}
vclp_fn_status_t F(smooth_step)(TYPE(smooth)*s,T x,T *out) {
    STEP(); FIN1(x); T y=P(blend_)(s->y,x,s->alpha); CHECK1(y); s->y=y; *out=y; return OK;
}
vclp_fn_status_t F(complementary_step)(TYPE(smooth)*s,T prediction,T measurement,T *out) {
    STEP(); FIN2(prediction,measurement); T y=P(blend_)(prediction,measurement,s->alpha); CHECK1(y); s->y=y; *out=y; return OK;
}
vclp_fn_status_t F(highpass_init)(TYPE(highpass)*s,T pole,T previous,T initial) {
    INIT(); FIN3(pole,previous,initial); POLE(pole); s->pole=pole; s->x=previous; s->y=initial; s->initialized=1; return OK;
}
vclp_fn_status_t F(highpass_reconfigure)(TYPE(highpass)*s,T pole) {
    READY(); POLE(pole); s->pole=pole; return OK;
}
vclp_fn_status_t F(highpass_reset)(TYPE(highpass)*s,T previous,T initial) {
    READY(); FIN2(previous,initial); s->x=previous; s->y=initial; return OK;
}
vclp_fn_status_t F(highpass_step)(TYPE(highpass)*s,T x,T *out) {
    STEP(); FIN1(x); T d=x-s->x; CHECK1(d); T a=s->y+d; CHECK1(a); T y=s->pole*a; CHECK1(y); s->x=x; s->y=y; *out=y; return OK;
}
static vclp_fn_status_t P(rate_config_)(T up,T down,T dt,T *u,T *d) {
    FIN3(up,down,dt); if(up<C(0)||down<C(0)||dt<=C(0)) return DOM;
    T a=up*dt,b=down*dt; CHECK2(a,b);
    if((up>C(0)&&a==C(0))||(down>C(0)&&b==C(0))) return DOM;
    *u=a; *d=b; return OK;
}
vclp_fn_status_t F(rate_init)(TYPE(rate)*s,T up,T down,T dt,T initial) {
    INIT(); FIN1(initial); T u,d; vclp_fn_status_t rc=P(rate_config_)(up,down,dt,&u,&d); if(rc) return rc;
    s->up=u; s->down=d; s->y=initial; s->initialized=1; return OK;
}
vclp_fn_status_t F(rate_reconfigure)(TYPE(rate)*s,T up,T down,T dt) {
    READY(); T u,d; vclp_fn_status_t rc=P(rate_config_)(up,down,dt,&u,&d); if(rc) return rc;
    s->up=u; s->down=d; return OK;
}
vclp_fn_status_t F(rate_reset)(TYPE(rate)*s,T initial) { READY(); FIN1(initial); s->y=initial; return OK; }
vclp_fn_status_t F(rate_step)(TYPE(rate)*s,T x,T *out) {
    STEP(); FIN1(x); T y=x;
    /* An overflowing difference is still a valid comparison to a finite bound. */
    if(x>s->y && x-s->y>s->up) { y=s->y+s->up; if(y>x) y=x; }
    else if(x<s->y && s->y-x>s->down) { y=s->y-s->down; if(y<x) y=x; }
    CHECK1(y); s->y=y; *out=y; return OK;
}
static vclp_fn_status_t P(int_config_)(T dt,uint32_t method) {
    FIN1(dt); return dt>C(0)&&method<=VCLP_FN_INTEGRATE_TRAPEZOID?OK:DOM;
}
vclp_fn_status_t F(integrator_init)(TYPE(integrator)*s,T dt,uint32_t method,T initial,T previous) {
    INIT(); FIN2(initial,previous); vclp_fn_status_t rc=P(int_config_)(dt,method); if(rc) return rc;
    s->dt=dt; s->method=method; s->sum=initial; s->correction=C(0); s->previous=previous; s->initialized=1; return OK;
}
vclp_fn_status_t F(integrator_reconfigure)(TYPE(integrator)*s,T dt,uint32_t method) {
    READY(); vclp_fn_status_t rc=P(int_config_)(dt,method); if(rc) return rc; s->dt=dt; s->method=method; return OK;
}
vclp_fn_status_t F(integrator_reset)(TYPE(integrator)*s,T initial,T previous) {
    READY(); FIN2(initial,previous); s->sum=initial; s->correction=C(0); s->previous=previous; return OK;
}
vclp_fn_status_t F(integrator_step)(TYPE(integrator)*s,T x,T *out) {
    STEP(); FIN1(x); T sample=s->method==VCLP_FN_INTEGRATE_FORWARD?s->previous:(s->method==VCLP_FN_INTEGRATE_BACKWARD?x:P(blend_)(s->previous,x,C(0.5)));
    T area=sample*s->dt; CHECK1(area); T delta=area-s->correction; CHECK1(delta);
    T y=s->sum+delta; CHECK1(y); T corr=(y-s->sum)-delta; CHECK1(corr);
    s->sum=y; s->correction=corr; s->previous=x; *out=y; return OK;
}
static vclp_fn_status_t P(diff_config_)(T dt,T alpha,T *inv) {
    FIN2(dt,alpha); ALPHA(alpha); if(dt<=C(0)) return DOM;
    T v=C(1)/dt; CHECK1(v); if(v<=C(0)) return DOM; *inv=v; return OK;
}
vclp_fn_status_t F(diff_init)(TYPE(diff)*s,T dt,T alpha,T previous,T initial) {
    INIT(); FIN2(previous,initial); T inv; vclp_fn_status_t rc=P(diff_config_)(dt,alpha,&inv); if(rc) return rc;
    s->inv_dt=inv; s->alpha=alpha; s->previous=previous; s->y=initial; s->initialized=1; return OK;
}
vclp_fn_status_t F(diff_reconfigure)(TYPE(diff)*s,T dt,T alpha) {
    READY(); T inv; vclp_fn_status_t rc=P(diff_config_)(dt,alpha,&inv); if(rc) return rc; s->inv_dt=inv; s->alpha=alpha; return OK;
}
vclp_fn_status_t F(diff_reset)(TYPE(diff)*s,T previous,T initial) { READY(); FIN2(previous,initial); s->previous=previous; s->y=initial; return OK; }
vclp_fn_status_t F(diff_step)(TYPE(diff)*s,T x,T *out) {
    STEP(); FIN1(x); T d=x-s->previous; CHECK1(d); d*=s->inv_dt; CHECK1(d);
    T y=P(blend_)(s->y,d,s->alpha); CHECK1(y); s->previous=x; s->y=y; *out=y; return OK;
}
static vclp_fn_status_t P(leaky_config_)(T tau,T dt,T *alpha,T *gain) {
    vclp_fn_status_t rc=P(time_args_)(tau,dt); if(rc) return rc;
    double a=-expm1(-(double)dt/(double)tau); T aa=(T)a,g;
    ALPHA(aa); rc=P(narrow_)((double)tau*a,&g); if(rc) return rc;
    if(g<=C(0)) return DOM;
    *alpha=aa; *gain=g; return OK;
}
vclp_fn_status_t F(leaky_init)(TYPE(leaky)*s,T tau,T dt,T initial) {
    INIT(); FIN1(initial); T a,g; vclp_fn_status_t rc=P(leaky_config_)(tau,dt,&a,&g); if(rc) return rc;
    s->alpha=a; s->gain=g; s->y=initial; s->initialized=1; return OK;
}
vclp_fn_status_t F(leaky_reconfigure)(TYPE(leaky)*s,T tau,T dt) {
    READY(); T a,g; vclp_fn_status_t rc=P(leaky_config_)(tau,dt,&a,&g); if(rc) return rc; s->alpha=a; s->gain=g; return OK;
}
vclp_fn_status_t F(leaky_reset)(TYPE(leaky)*s,T initial) { READY(); FIN1(initial); s->y=initial; return OK; }
vclp_fn_status_t F(leaky_step)(TYPE(leaky)*s,T x,T *out) {
    STEP(); FIN1(x); T g=s->gain*x; CHECK1(g); T y;
    if(s->alpha>C(0.5)) y=(C(1)-s->alpha)*s->y+g;
    else { T d=g-s->alpha*s->y; CHECK1(d); y=s->y+d; }
    CHECK1(y); s->y=y; *out=y; return OK;
}

/* Normalized denominator 1+a1*z^-1+a2*z^-2. Validate after narrowing. */
vclp_fn_status_t F(sos_validate)(const TYPE(sos_coeff)*c) {
    if(!c) return INV;
    FIN3(c->b0,c->b1,c->b2); FIN2(c->a1,c->a2);
    double a1=(double)c->a1,a2=(double)c->a2;
    return fabs(a2)<1.0 && fabs(a1)<1.0+a2 ? OK:DOM;
}
static vclp_fn_status_t P(design_args_)(uint32_t kind,T fs,T fc) {
    FIN2(fs,fc); if(kind>VCLP_FN_FILTER_NOTCH||fs<=C(0)||fc<=C(0)||(double)fc/(double)fs>=0.5) return DOM; return OK;
}
/* Gain admission against the quantized coefficient transfer function.
 * Conservative denominator summation order near the unit-circle boundary. */
static int P(unity_)(const TYPE(sos_coeff)*c,int nyquist) {
    double sign=nyquist?-1.0:1.0;
    double den=(1.0+sign*(double)c->a1)+(double)c->a2;
    double num=((double)c->b0+sign*(double)c->b1)+(double)c->b2;
    return den>0 && isfinite(num) && fabs(num/den-1.0)<=GAIN_TOL;
}
static vclp_fn_status_t P(coeff_)(uint32_t kind,double sh,double ch,double q,int first,TYPE(sos_coeff)*out) {
    double b0,b1,b2,a1,a2;
    if(first) {
        double d=sh+ch; a1=(sh-ch)/d; a2=0;
        b0=kind==VCLP_FN_FILTER_LOWPASS?sh/d:ch/d; b1=kind==VCLP_FN_FILTER_LOWPASS?b0:-b0; b2=0;
    } else {
        double alpha=sh*ch/q, d=1.0+alpha;
        a1=-2.0*(ch*ch-sh*sh)/d; a2=(1.0-alpha)/d;
        b0=kind==VCLP_FN_FILTER_LOWPASS?sh*sh/d:(kind==VCLP_FN_FILTER_HIGHPASS?ch*ch/d:1.0/d);
        b1=kind==VCLP_FN_FILTER_LOWPASS?2*b0:(kind==VCLP_FN_FILTER_HIGHPASS?-2*b0:a1); b2=b0;
    }
    TYPE(sos_coeff) c; vclp_fn_status_t rc;
    if((rc=P(narrow_)(b0,&c.b0))||(rc=P(narrow_)(b1,&c.b1))||(rc=P(narrow_)(b2,&c.b2))||(rc=P(narrow_)(a1,&c.a1))||(rc=P(narrow_)(a2,&c.a2))) return rc;
    rc=F(sos_validate)(&c); if(rc) return rc;
    if(kind!=VCLP_FN_FILTER_HIGHPASS&&!P(unity_)(&c,0)) return DOM;
    if(kind!=VCLP_FN_FILTER_LOWPASS&&!P(unity_)(&c,1)) return DOM;
    *out=c; return OK;
}
vclp_fn_status_t F(sos_design)(uint32_t kind,T fs,T fc,T q,TYPE(sos_coeff)*out) {
    if(!out) return INV;
    FIN1(q); vclp_fn_status_t rc=P(design_args_)(kind,fs,fc); if(rc) return rc; if(q<=C(0)) return DOM;
    double w=3.14159265358979323846*((double)fc/(double)fs);
    return P(coeff_)(kind,sin(w),cos(w),(double)q,0,out);
}
vclp_fn_status_t F(pt2_design)(T fs,T fn,T damping,TYPE(sos_coeff)*out) {
    if(!out) return INV;
    FIN1(damping); vclp_fn_status_t rc=P(design_args_)(VCLP_FN_FILTER_LOWPASS,fs,fn); if(rc) return rc;
    if(damping<=C(0)) return DOM;
    double q=0.5/(double)damping; if(!isfinite(q)||q<=0) return DOM;
    double w=3.14159265358979323846*((double)fn/(double)fs);
    return P(coeff_)(VCLP_FN_FILTER_LOWPASS,sin(w),cos(w),q,0,out);
}
vclp_fn_status_t F(butterworth)(uint32_t kind,T fs,T fc,uint32_t order,TYPE(sos_coeff)*out,uint32_t capacity) {
    if(!out) return INV;
    vclp_fn_status_t rc=P(design_args_)(kind,fs,fc); if(rc) return rc;
    if(kind==VCLP_FN_FILTER_NOTCH||order==0||order>VCLP_FN_BUTTERWORTH_MAX_ORDER||capacity<(order+1)/2) return DOM;
    TYPE(sos_coeff) c[(VCLP_FN_BUTTERWORTH_MAX_ORDER+1)/2]; uint32_t n=0;
    double pi=3.14159265358979323846,w=pi*((double)fc/(double)fs),sh=sin(w),ch=cos(w);
    if(order%2) { rc=P(coeff_)(kind,sh,ch,1,1,&c[n]); if(rc) return rc; ++n; }
    for(uint32_t k=order/2;k>0;--k) {
        double q=1.0/(2.0*sin((2.0*(double)k-1.0)*pi/(2.0*(double)order)));
        rc=P(coeff_)(kind,sh,ch,q,0,&c[n]); if(rc) return rc; ++n;
    }
    for(uint32_t k=0;k<n;++k) out[k]=c[k];
    return OK;
}
static vclp_fn_status_t P(sos_next_)(const TYPE(biquad)*s,T x,T *y,T *z1,T *z2) {
    T v=s->c.b0*x+s->z1; CHECK1(v);
    T a=s->c.b1*x-s->c.a1*v; CHECK1(a); a+=s->z2; CHECK1(a);
    T b=s->c.b2*x-s->c.a2*v; CHECK1(b); *y=v; *z1=a; *z2=b; return OK;
}
vclp_fn_status_t F(biquad_init)(TYPE(biquad)*s,const TYPE(sos_coeff)*c,T z1,T z2) {
    INIT(); if(!c||overlap(s,sizeof(*s),c,sizeof(*c))) return INV;
    FIN2(z1,z2); vclp_fn_status_t rc=F(sos_validate)(c); if(rc) return rc;
    s->c=*c; s->z1=z1; s->z2=z2; s->initialized=1; return OK;
}
vclp_fn_status_t F(biquad_reconfigure)(TYPE(biquad)*s,const TYPE(sos_coeff)*c) {
    READY(); if(!c||overlap(s,sizeof(*s),c,sizeof(*c))) return INV;
    vclp_fn_status_t rc=F(sos_validate)(c); if(rc) return rc; s->c=*c; return OK;
}
vclp_fn_status_t F(biquad_reset)(TYPE(biquad)*s,T z1,T z2) { READY(); FIN2(z1,z2); s->z1=z1; s->z2=z2; return OK; }
vclp_fn_status_t F(biquad_step)(TYPE(biquad)*s,T x,T *out) {
    STEP(); FIN1(x); T y,a,b; vclp_fn_status_t rc=P(sos_next_)(s,x,&y,&a,&b); if(rc) return rc; s->z1=a; s->z2=b; *out=y; return OK;
}
static vclp_fn_status_t P(cascade_config_)(TYPE(cascade)*s,const TYPE(sos_coeff)*c,uint32_t count) {
    if(!c) return INV;
    if(count==0||count>VCLP_FN_SOS_MAX_SECTIONS) return DOM;
    if(overlap(s,sizeof(*s),c,sizeof(*c)*count)) return INV;
    for(uint32_t i=0;i<count;++i) { vclp_fn_status_t rc=F(sos_validate)(&c[i]); if(rc) return rc; }
    return OK;
}
vclp_fn_status_t F(cascade_init)(TYPE(cascade)*s,const TYPE(sos_coeff)*c,uint32_t count) {
    INIT(); vclp_fn_status_t rc=P(cascade_config_)(s,c,count); if(rc) return rc;
    for(uint32_t i=0;i<count;++i) { s->section[i].c=c[i]; s->section[i].z1=C(0); s->section[i].z2=C(0); s->section[i].initialized=1; }
    s->count=count; s->initialized=1; return OK;
}
vclp_fn_status_t F(cascade_reconfigure)(TYPE(cascade)*s,const TYPE(sos_coeff)*c,uint32_t count) {
    READY(); if(count!=s->count) return DOM;
    vclp_fn_status_t rc=P(cascade_config_)(s,c,count); if(rc) return rc;
    for(uint32_t i=0;i<count;++i) s->section[i].c=c[i];
    return OK;
}
vclp_fn_status_t F(cascade_reset)(TYPE(cascade)*s) {
    READY(); if(!s->count||s->count>VCLP_FN_SOS_MAX_SECTIONS) return DOM;
    for(uint32_t i=0;i<s->count;++i) { s->section[i].z1=C(0); s->section[i].z2=C(0); } return OK;
}
vclp_fn_status_t F(cascade_step)(TYPE(cascade)*s,T x,T *out) {
    STEP(); FIN1(x); if(!s->count||s->count>VCLP_FN_SOS_MAX_SECTIONS) return DOM;
    T next[VCLP_FN_SOS_MAX_SECTIONS][2],y=x;
    for(uint32_t i=0;i<s->count;++i) { vclp_fn_status_t rc=P(sos_next_)(&s->section[i],y,&y,&next[i][0],&next[i][1]); if(rc) return rc; }
    for(uint32_t i=0;i<s->count;++i) { s->section[i].z1=next[i][0]; s->section[i].z2=next[i][1]; }
    *out=y; return OK;
}
static vclp_fn_status_t P(fir_valid_)(const TYPE(fir)*s) {
    if(!s->workspace||!s->count||s->count>VCLP_FN_FIR_MAX_TAPS||s->head>=s->count) return DOM;
    return OK;
}
static vclp_fn_status_t P(fir_config_)(TYPE(fir)*s,const T *c,uint32_t count,T *w) {
    if(!c||!w) return INV;
    if(!count||count>VCLP_FN_FIR_MAX_TAPS) return DOM;
    size_t n=sizeof(T)*count;
    if(overlap(s,sizeof(*s),w,2*n)||overlap(s,sizeof(*s),c,n)||overlap(c,n,w,2*n)) return INV;
    for(uint32_t i=0;i<count;++i) FIN1(c[i]);
    return OK;
}
vclp_fn_status_t F(fir_init)(TYPE(fir)*s,const T *c,uint32_t count,T *workspace,uint32_t capacity,T initial) {
    INIT(); if(!c||!workspace) return INV; FIN1(initial);
    if(!count||count>VCLP_FN_FIR_MAX_TAPS||capacity<2*count) return DOM;
    vclp_fn_status_t rc=P(fir_config_)(s,c,count,workspace); if(rc) return rc;
    for(uint32_t i=0;i<count;++i) { workspace[i]=c[i]; workspace[count+i]=initial; }
    s->workspace=workspace; s->count=count; s->head=0; s->initialized=1; return OK;
}
vclp_fn_status_t F(fir_reconfigure)(TYPE(fir)*s,const T *c,uint32_t count) {
    READY(); vclp_fn_status_t rc=P(fir_valid_)(s); if(rc) return rc; if(count!=s->count) return DOM;
    rc=P(fir_config_)(s,c,count,s->workspace); if(rc) return rc;
    for(uint32_t i=0;i<count;++i) s->workspace[i]=c[i];
    return OK;
}
vclp_fn_status_t F(fir_reset)(TYPE(fir)*s,T initial) {
    READY(); FIN1(initial); vclp_fn_status_t rc=P(fir_valid_)(s); if(rc) return rc;
    for(uint32_t i=0;i<s->count;++i) s->workspace[s->count+i]=initial;
    s->head=0; return OK;
}
vclp_fn_status_t F(fir_step)(TYPE(fir)*s,T x,T *out) {
    STEP(); vclp_fn_status_t rc=P(fir_valid_)(s); if(rc) return rc;
    uint32_t n=s->count; T *w=s->workspace;
    if(overlap(w,2*n*sizeof(T),out,sizeof(*out))) return INV;
    FIN1(x); T sum=w[0]*x,correction=C(0); CHECK1(sum); uint32_t k=s->head;
    /* Kahan accumulation in T; ring writes occur only after a finite dot product. */
    for(uint32_t i=1;i<n;++i) {
        k=k?k-1:n-1; T p=w[i]*w[n+k]; CHECK1(p); T d=p-correction; CHECK1(d);
        T y=sum+d; CHECK1(y); correction=(y-sum)-d; CHECK1(correction); sum=y;
    }
    w[n+s->head]=x; s->head=s->head+1==n?0:s->head+1; *out=sum; return OK;
}
#undef POLE
#undef ALPHA
#undef CHECK2
#undef CHECK1
#undef FIN3
#undef FIN2
#undef FIN1
#undef STEP
#undef READY
#undef INIT
#undef OV
#undef DOM
#undef NF
#undef INV
#undef OK
#undef C
#undef P
#undef TYPE
#undef F
#undef F1
#undef F0
#undef CAT
#undef CAT_
