#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define F(a) CAT(a,S)
#define TYPE(a) CAT(F(a),_t)
#define CFG TYPE(vclp_fn_pid_config_)
#define PREP TYPE(vclp_fn_pid_prepared_)
#define STATE TYPE(vclp_fn_pid_)
#define INPUT TYPE(vclp_fn_pid_input_)
#define OUTPUT TYPE(vclp_fn_pid_output_)
#define C(x) ((T)(x))
#define FIN(x) isfinite(x)
#define CHECK(x) do { if (!FIN(x)) return VCLP_FN_OVERFLOW; } while (0)
#define OK VCLP_FN_OK
#define INVALID VCLP_FN_INVALID_ARGUMENT
#define DOMAIN VCLP_FN_DOMAIN
#define NONFINITE VCLP_FN_NONFINITE
#define OVERFLOW VCLP_FN_OVERFLOW
#define NOTINIT VCLP_FN_NOT_INITIALIZED
#define TRY(x) do { vclp_fn_status_t rc_=(x); if (rc_!=OK) return rc_; } while (0)
static int F(overlap_)(const void *a,size_t na,const void *b,size_t nb) {
    uintptr_t x=(uintptr_t)a,y=(uintptr_t)b;
    return x<=y ? y-x<na : x-y<nb;
}
#define OVER(a,b) F(overlap_)(a,sizeof(*(a)),b,sizeof(*(b)))
static T F(limit_)(T v,T lo,T hi) { return v<lo?lo:v>hi?hi:v; }
static vclp_fn_status_t F(config_valid_)(const CFG *c) {
    if (!FIN(c->kp)||!FIN(c->ki)||!FIN(c->kd)||!FIN(c->dt)||!FIN(c->derivative_tau)||
        !FIN(c->beta)||!FIN(c->gamma)||!FIN(c->kaw)||!FIN(c->u_min)||!FIN(c->u_max)||
        !FIN(c->i_min)||!FIN(c->i_max)) return NONFINITE;
    if (c->kp<C(0)||c->ki<C(0)||c->kd<C(0)||c->dt<=C(0)||c->derivative_tau<C(0)||
        c->beta<C(0)||c->beta>C(1)||c->gamma<C(0)||c->gamma>C(1)||c->kaw<C(0)||
        c->u_min>c->u_max||c->i_min>c->i_max||c->method>VCLP_FN_CONTROL_TRAPEZOID||
        c->anti_windup>VCLP_FN_AW_BACK_CALCULATION) return DOMAIN;
    return OK;
}
static vclp_fn_status_t F(prepared_valid_)(const PREP *p) {
    if (p->initialized!=1u) return p->initialized==0u?NOTINIT:DOMAIN;
    TRY(F(config_valid_)(&p->c));
    if (!FIN(p->ki_dt)||!FIN(p->inv_dt)||!FIN(p->alpha)||!FIN(p->aw_dt)) return NONFINITE;
    if (p->ki_dt<C(0)||p->inv_dt<C(0)||p->alpha<C(0)||p->alpha>C(1)||p->aw_dt<C(0)||p->aw_dt>C(1)||
        (p->c.ki>C(0) && p->ki_dt<=C(0)) || (p->c.ki==C(0) && p->ki_dt!=C(0)) ||
        (p->c.kd>C(0) && (p->inv_dt<=C(0)||p->alpha<=C(0))) ||
        (p->c.kd==C(0) && (p->inv_dt!=C(0)||p->alpha!=C(0))) ||
        (p->c.anti_windup!=VCLP_FN_AW_BACK_CALCULATION && p->aw_dt!=C(0))) return DOMAIN;
    return OK;
}
vclp_fn_status_t F(vclp_fn_pid_prepare_)(const CFG *c,PREP *out) {
    if (!c||!out||OVER(c,out)) return INVALID;
    TRY(F(config_valid_)(c));
    PREP p={0}; p.c=*c; p.initialized=1u;
    p.ki_dt=c->ki*c->dt; CHECK(p.ki_dt);
    if (c->kd>C(0)) {
        p.inv_dt=C(1)/c->dt; CHECK(p.inv_dt);
        /* Binary64 transcendental calculation at configuration time only. */
        p.alpha=c->derivative_tau==C(0)?C(1):(T)(-expm1(-(double)c->dt/(double)c->derivative_tau));
    }
    if (c->anti_windup==VCLP_FN_AW_BACK_CALCULATION) {
        p.aw_dt=c->kaw*c->dt; CHECK(p.aw_dt);
        if (c->kaw>C(0)&&p.aw_dt==C(0)) return DOMAIN;
    }
    TRY(F(prepared_valid_)(&p)); *out=p; return OK;
}
static vclp_fn_status_t F(state_valid_)(const STATE *s) {
    if (s->initialized!=1u) return s->initialized==0u?NOTINIT:DOMAIN;
    if (s->config.initialized!=1u||s->last_mode>VCLP_FN_CONTROL_MANUAL||s->pending_track>1u) return DOMAIN;
    /* Config and state are immutable to callers after init. Do not repeat full
       coefficient admission in the fast path. */
    return OK;
}
vclp_fn_status_t F(vclp_fn_pid_init_)(STATE *s,const PREP *p,T r,T y,T integral,T rate) {
    if (!s||!p||OVER(s,p)) return INVALID;
    TRY(F(prepared_valid_)(p));
    if (!FIN(r)||!FIN(y)||!FIN(integral)||!FIN(rate)) return NONFINITE;
    if (p->c.ki==C(0)?integral!=C(0):(integral<p->c.i_min||integral>p->c.i_max)) return DOMAIN;
    if (p->c.kd==C(0)&&rate!=C(0)) return DOMAIN;
    STATE n={0}; n.config=*p; n.integral=integral; n.rate=rate;
    n.previous_r=r; n.previous_y=y; n.initialized=1u; *s=n; return OK;
}
vclp_fn_status_t F(vclp_fn_pid_reset_)(STATE *s,T r,T y,T integral,T rate) {
    if (!s) return INVALID;
    TRY(F(state_valid_)(s));
    PREP p=s->config;
    return F(vclp_fn_pid_init_)(s,&p,r,y,integral,rate);
}
vclp_fn_status_t F(vclp_fn_pid_reconfigure_)(STATE *s,const PREP *p,uint32_t policy) {
    if (!s||!p||OVER(s,p)) return INVALID;
    TRY(F(state_valid_)(s)); TRY(F(prepared_valid_)(p));
    if (policy>VCLP_FN_CONTROL_TRACK_NEXT||p->c.dt!=s->config.c.dt) return DOMAIN;
    STATE n=*s;
    if (p->c.ki==C(0)) n.integral=C(0);
    else if (n.integral<p->c.i_min||n.integral>p->c.i_max) {
        if (policy==VCLP_FN_CONTROL_PRESERVE) return DOMAIN;
        n.integral=F(limit_)(n.integral,p->c.i_min,p->c.i_max);
    }
    if (p->c.kd==C(0)||s->config.c.kd==C(0)) n.rate=C(0);
    n.correction=C(0); n.config=*p;
    n.pending_track=(policy==VCLP_FN_CONTROL_TRACK_NEXT && n.next_sequence!=0u)?1u:0u;
    *s=n; return OK;
}
static vclp_fn_status_t F(weighted_)(T weight,T r,T y,T *out) {
    T v=weight*r-y; CHECK(v); *out=v; return OK;
}
static vclp_fn_status_t F(model_)(T p,T i,T d,T ff,T *out) {
    T v=p+i; CHECK(v); v+=d; CHECK(v); v+=ff; CHECK(v); *out=v; return OK;
}
static vclp_fn_status_t F(track_)(const CFG *c,T target,T p,T d,T ff,T *i) {
    if (c->ki==C(0)) { *i=C(0); return OK; }
    T v=target-ff; CHECK(v); v-=d; CHECK(v); v-=p; CHECK(v);
    *i=F(limit_)(v,c->i_min,c->i_max); return OK;
}
static vclp_fn_status_t F(accumulate_)(const CFG *c,T old,T correction,T delta,T *i,T *corr) {
    T z=delta-correction; CHECK(z);
    T sum=old+z; CHECK(sum);
    T rounded=sum-old; CHECK(rounded);
    T err=rounded-z; CHECK(err);
    *i=F(limit_)(sum,c->i_min,c->i_max);
    *corr=*i!=sum?C(0):err;
    return OK;
}
vclp_fn_status_t F(vclp_fn_pid_step_)(STATE *s,const INPUT *in,OUTPUT *out) {
    if (!s||!in||!out||OVER(s,in)||OVER(s,out)||OVER(in,out)) return INVALID;
    TRY(F(state_valid_)(s));
    if (in->mode>VCLP_FN_CONTROL_MANUAL||in->external_valid>1u) return DOMAIN;
    if (!FIN(in->setpoint)||!FIN(in->measurement)||!FIN(in->feedforward)||
        !FIN(in->manual)||!FIN(in->realized_previous)) return NONFINITE;
    if (s->next_sequence==UINT64_MAX) return OVERFLOW;
    const int previous=s->next_sequence!=0u;
    if (in->external_valid && (!previous||in->realized_sequence!=s->next_sequence-1u)) return DOMAIN;
    const PREP *q=&s->config; const CFG *c=&q->c;
    const T r=in->setpoint,y=in->measurement,ff=in->feedforward;
    T p=C(0),d=C(0),rate=s->rate,i=s->integral,corr=s->correction;
    if (c->kp>C(0)) { T e; TRY(F(weighted_)(c->beta,r,y,&e)); p=c->kp*e; CHECK(p); }
    if (c->kd>C(0)) {
        T a,b; TRY(F(weighted_)(c->gamma,r,y,&a)); TRY(F(weighted_)(c->gamma,s->previous_r,s->previous_y,&b));
        T diff=a-b; CHECK(diff); T slope=diff*q->inv_dt; CHECK(slope);
        rate=(C(1)-q->alpha)*rate+q->alpha*slope; CHECK(rate);
        d=c->kd*rate; CHECK(d);
    }
    const T actual=previous?(in->external_valid?in->realized_previous:s->last_limited):C(0);
    const int manual=in->mode==VCLP_FN_CONTROL_MANUAL;
    const int transfer=!manual && previous && (s->last_mode==VCLP_FN_CONTROL_MANUAL||s->pending_track);
    OUTPUT o={0}; o.p=p; o.d=d; o.feedforward=ff; o.sequence=s->next_sequence;
    if (manual||transfer) {
        /* Manual command is current; external feedback is necessarily previous. */
        o.tracking=1u;
        o.tracking_target=F(limit_)(manual?in->manual:actual,c->u_min,c->u_max);
        TRY(F(track_)(c,o.tracking_target,p,d,ff,&i)); corr=C(0);
    } else if (c->ki>C(0)) {
        T e=r-y; CHECK(e); T drive=e;
        if (c->method!=VCLP_FN_CONTROL_BACKWARD) {
            T ep=s->previous_r-s->previous_y; CHECK(ep);
            drive=c->method==VCLP_FN_CONTROL_FORWARD?ep:C(0.5)*ep+C(0.5)*e;
        }
        T delta=q->ki_dt*drive; CHECK(delta);
        if (c->anti_windup==VCLP_FN_AW_CONDITIONAL) {
            T candidate,cc,raw;
            TRY(F(accumulate_)(c,i,corr,delta,&candidate,&cc));
            TRY(F(model_)(p,candidate,d,ff,&raw));
            const int external_block=previous&&in->external_valid&&
                ((delta>C(0)&&actual<s->last_limited)||(delta<C(0)&&actual>s->last_limited));
            if (!external_block) {
                if ((delta>C(0)&&raw>c->u_max)||(delta<C(0)&&raw<c->u_min)) {
                    /* Admit only the part of an outward increment that reaches
                       the limit; never strand an unsaturated I-only controller. */
                    T before,boundary;
                    TRY(F(model_)(p,i,d,ff,&before));
                    if ((delta>C(0)&&before<c->u_max)||(delta<C(0)&&before>c->u_min)) {
                        TRY(F(track_)(c,delta>C(0)?c->u_max:c->u_min,p,d,ff,&boundary));
                        i=delta>C(0)?F(limit_)(boundary,i,candidate):F(limit_)(boundary,candidate,i);
                        corr=C(0);
                    }
                } else { i=candidate; corr=cc; }
            }
        } else {
            if (previous && c->anti_windup==VCLP_FN_AW_BACK_CALCULATION && q->aw_dt>C(0)) {
                T mismatch=actual-s->last_raw; CHECK(mismatch);
                T back=q->aw_dt*mismatch; CHECK(back); delta+=back; CHECK(delta);
            }
            T candidate,cc; TRY(F(accumulate_)(c,i,corr,delta,&candidate,&cc)); i=candidate; corr=cc;
        }
    }
    o.i=i; TRY(F(model_)(p,i,d,ff,&o.model));
    o.raw=manual?in->manual:o.model;
    o.limited=F(limit_)(o.raw,c->u_min,c->u_max);
    /* A saturated output alone does not demonstrate a matched controller. */
    o.matched=o.tracking && o.model==o.tracking_target && (!transfer || o.tracking_target==actual);
    s->integral=i; s->correction=corr; s->rate=rate; s->previous_r=r; s->previous_y=y;
    s->last_raw=o.raw; s->last_limited=o.limited; s->last_mode=in->mode;
    s->pending_track=0u; ++s->next_sequence; *out=o; return OK;
}
#undef TRY
#undef NOTINIT
#undef OVERFLOW
#undef NONFINITE
#undef DOMAIN
#undef INVALID
#undef OK
#undef CHECK
#undef FIN
#undef C
#undef OVER
#undef OUTPUT
#undef INPUT
#undef STATE
#undef PREP
#undef CFG
#undef TYPE
#undef F
#undef CAT
#undef CAT_
