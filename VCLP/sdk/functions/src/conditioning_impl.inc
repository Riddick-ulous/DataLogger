#define CAT_I(a,b) a##b
#define CAT(a,b) CAT_I(a,b)
#define F(n) CAT(vclp_fn_##n##_,S)
#define K(n) CAT(CAT(vclp_fn_##n##_,S),_t)
#define L(n) CAT(fl07_##n##_,S)
#define OK VCLP_FN_OK
#define ARG VCLP_FN_INVALID_ARGUMENT
#define DOM VCLP_FN_DOMAIN
#define NF VCLP_FN_NONFINITE
#define OV VCLP_FN_OVERFLOW
static int L(policy)(uint32_t p) { return p<=VCLP_FN_LOOKUP_EXTRAPOLATE; }
static int L(axis)(const T *a,uint32_t n,uint32_t p) {
 if(!a||n<1||n>VCLP_FN_LOOKUP_MAX_AXIS||!L(policy)(p)||(n==1&&p==VCLP_FN_LOOKUP_EXTRAPOLATE)) return DOM;
 for(uint32_t i=0;i<n;++i) { if(!isfinite(a[i]))return NF; if(i&&!(a[i]>a[i-1]))return DOM; }
 return OK;
}
vclp_fn_status_t F(lookup_validate)(const K(lookup) *t) {
 if(!t||!t->x||!t->values||(t->ny&&!t->y)) return ARG;
 int rc=L(axis)(t->x,t->nx,t->px); if(rc)return rc;
 if(t->ny){ rc=L(axis)(t->y,t->ny,t->py); if(rc)return rc; }
 else if(t->y||t->py!=VCLP_FN_REJECT) return DOM;
 uint32_t n=t->nx*(t->ny?t->ny:1u);
 for(uint32_t i=0;i<n;++i) if(!isfinite(t->values[i])) return NF;
 return OK;
}
static int L(bracket)(const T *a,uint32_t n,uint32_t p,T x,uint32_t *lo,uint32_t *hi,T *w) {
 if(!isfinite(x))return NF;
 if(p==VCLP_FN_REJECT&&(x<a[0]||x>a[n-1]))return DOM;
 if(n==1){*lo=*hi=0;*w=0;return OK;}
 uint32_t l=0,h=n-1;
 while(h-l>1){uint32_t mid=l+(h-l)/2;if(x<a[mid])h=mid;else l=mid;}
 *lo=l;*hi=h;
 if(p!=VCLP_FN_LOOKUP_EXTRAPOLATE || (x>=a[l]&&x<=a[h])) return F(normalize)(x,a[l],a[h],p==VCLP_FN_REJECT?VCLP_FN_REJECT:VCLP_FN_CLAMP,w);
 /* Scale if direct differences overflow. No hidden threshold. */
 T num=x-a[l],den=a[h]-a[l];
 if(!isfinite(num)||!isfinite(den)){num=x*(T)0.5-a[l]*(T)0.5;den=a[h]*(T)0.5-a[l]*(T)0.5;}
 if(!(den>0))return OV;
 T v=num/den;if(!isfinite(v))return OV;*w=v;return OK;
}
static int L(interp)(T a,T b,T w,T *out){
 if(w>=0&&w<=1)return F(lerp)(a,b,w,out);
 if(a==b){*out=a;return OK;}
 T d=b-a;if(!isfinite(d))return OV;
 T v=d*w;if(!isfinite(v))return OV;
 v=a+v;if(!isfinite(v))return OV;*out=v;return OK;
}
vclp_fn_status_t F(lookup_eval)(const K(lookup) *t,T x,T y,T *out){
 if(!out||!t)return ARG;
 int rc=F(lookup_validate)(t);if(rc)return rc;
 if(overlap(out,sizeof *out,t,sizeof *t)||overlap(out,sizeof *out,t->x,t->nx*sizeof(T))||overlap(out,sizeof *out,t->values,t->nx*(t->ny?t->ny:1u)*sizeof(T))||(t->ny&&overlap(out,sizeof *out,t->y,t->ny*sizeof(T))))return ARG;
 if(!isfinite(y))return NF;
 if(!t->ny&&y!=0)return DOM;
 uint32_t i,j,k=0,l=0;T wx,wy=0,a,b,v;
 rc=L(bracket)(t->x,t->nx,t->px,x,&i,&j,&wx);if(rc)return rc;
 if(t->ny){rc=L(bracket)(t->y,t->ny,t->py,y,&k,&l,&wy);if(rc)return rc;}
 rc=L(interp)(t->values[k*t->nx+i],t->values[k*t->nx+j],wx,&a);if(rc)return rc;
 if(t->ny){rc=L(interp)(t->values[l*t->nx+i],t->values[l*t->nx+j],wx,&b);if(rc)return rc;rc=L(interp)(a,b,wy,&v);if(rc)return rc;}else v=a;
 *out=v;return OK;
}
vclp_fn_status_t F(observation_assess)(const K(observation) *a,const vclp_fn_quality_clock_t *c,uint32_t unit,uint64_t age,uint8_t reject,vclp_fn_quality_view_t *out){
 if(!a||!out||overlap(a,sizeof *a,out,sizeof *out))return ARG;
 vclp_fn_quality_view_t v;int rc=vclp_fn_quality_assess(&a->meta,c,unit,age,reject,&v);if(rc)return rc;
 if(a->meta.received&&!isfinite(a->value)){v.quality|=VCLP_FN_Q_RANGE;v.usable=0;}
 if(c&&overlap(c,sizeof *c,out,sizeof *out))return ARG;
 *out=v;return OK;
}
/* Update history only for an ordered distinct observation. A quality failure on
 * a repeated observation latches rejection until the next distinct sample. */
static int L(track)(K(source_history) *h,const K(observation) *a,vclp_fn_quality_view_t *v,uint32_t expected,uint8_t reject,int *fresh,int *boundary){
 *fresh=0;*boundary=0;
 if(!a->meta.received){h->accepted=0;return OK;}
 if(a->meta.source_id!=expected){v->usable=0;h->accepted=0;*boundary=1;return OK;}
 if(h->seen&&!same_source(&h->observation.meta,&a->meta)){*boundary=1;h->seen=0;h->accepted=0;}
 if(a->meta.quality&VCLP_FN_Q_SOURCE_RESET){*boundary=1;h->accepted=0;h->observation=*a;h->seen=1;h->gap=0;v->usable=0;return OK;}
 if(h->seen){
  uint32_t delta=a->meta.source_seq-h->observation.meta.source_seq;
  if(delta==0){
   if(a->meta.source_ns!=h->observation.meta.source_ns||memcmp(&a->value,&h->observation.value,sizeof(T))!=0){v->usable=0;h->accepted=0;return OK;}
   if(h->gap){v->quality|=VCLP_FN_Q_GAP;if(reject&VCLP_FN_Q_GAP)v->usable=0;}
   if(!h->accepted)v->usable=0;
   if(!v->usable)h->accepted=0;
   return OK;
  }
  if(delta>=UINT32_C(0x80000000)||a->meta.source_ns<h->observation.meta.source_ns){v->usable=0;h->accepted=0;return OK;}
  h->gap=(uint8_t)(delta>1);if(h->gap){v->quality|=VCLP_FN_Q_GAP;if(reject&VCLP_FN_Q_GAP)v->usable=0;}
 }else h->gap=0;
 h->observation=*a;h->seen=1;h->accepted=v->usable;*fresh=1;return OK;
}
static int L(fallback_config)(const K(fallback_config) *c){
 if(!c)return ARG;
 if(!isfinite(c->substitute))return NF;
 if(!c->source[0]||!c->source[1]||c->source[0]==c->source[1]||!c->unit_id||!c->recovery_samples||c->policy>VCLP_FN_FALLBACK_HOLD_THEN_SUBSTITUTE||c->return_mode>VCLP_FN_RETURN_CONTROLLED||!mask_ok(c->reject_mask))return DOM;
 return OK;
}
vclp_fn_status_t F(fallback_init)(K(fallback) *s,const K(fallback_config) *c){
 if(!s||!c||overlap(s,sizeof *s,c,sizeof *c))return ARG;
 int rc=L(fallback_config)(c);if(rc)return rc;K(fallback) n={0};n.config=*c;n.initialized=1;*s=n;return OK;
}
vclp_fn_status_t F(fallback_reset)(K(fallback) *s){if(!s)return ARG;int rc=marker(s->initialized);if(rc)return rc;K(fallback_config)c=s->config;return F(fallback_init)(s,&c);}
vclp_fn_status_t F(fallback_reconfigure)(K(fallback) *s,const K(fallback_config) *c){if(!s)return ARG;int rc=marker(s->initialized);return rc?rc:F(fallback_init)(s,c);}
vclp_fn_status_t F(fallback_step)(K(fallback) *s,const K(observation) *p,const K(observation) *q,const vclp_fn_quality_clock_t *c,uint32_t allow,K(selection) *out){
 if(!s||!p||!q||!c||!out||overlap(s,sizeof *s,out,sizeof *out)||overlap(s,sizeof *s,p,sizeof *p)||overlap(s,sizeof *s,q,sizeof *q)||overlap(s,sizeof *s,c,sizeof *c)||overlap(out,sizeof *out,p,sizeof *p)||overlap(out,sizeof *out,q,sizeof *q)||overlap(out,sizeof *out,c,sizeof *c))return ARG;
 int rc=marker(s->initialized);if(rc)return rc;rc=L(fallback_config)(&s->config);if(rc)return rc;
 if(!clock_ok(c)||allow>1)return DOM;
 K(fallback) n=*s;K(selection) r={0};r.original[0]=*p;r.original[1]=*q;r.previous_kind=s->last_kind;
 if(n.clock.known&&c->known&&n.clock.domain==c->domain&&n.clock.epoch==c->epoch&&c->now_ns<n.clock.now_ns)return DOM;
 if(!c->known||!n.clock.known||n.clock.domain!=c->domain||n.clock.epoch!=c->epoch){memset(n.history,0,sizeof n.history);n.held_valid=0;n.recovery=0;n.active=0;n.primary_blocked=0;}
 n.clock=*c;
 int fresh[2],boundary[2];const K(observation)*a[2]={p,q};
 for(uint32_t i=0;i<2;++i){rc=F(observation_assess)(a[i],c,n.config.unit_id,n.config.max_age_ns,n.config.reject_mask,&r.assessment[i]);if(rc)return rc;
  L(track)(&n.history[i],a[i],&r.assessment[i],n.config.source[i],n.config.reject_mask,&fresh[i],&boundary[i]);
  if(boundary[i]&&n.held_valid&&n.held.meta.source_id==n.config.source[i])n.held_valid=0;
 }
 if(!r.assessment[0].usable||boundary[0]){n.recovery=0;if(n.active==VCLP_FN_SELECTION_PRIMARY)n.primary_blocked=1;}
 if(r.assessment[0].usable&&fresh[0])n.recovery=inc_to(n.recovery,n.config.recovery_samples);
 uint32_t chosen=2;
 if(n.primary_blocked||n.active==VCLP_FN_SELECTION_SECONDARY){
  if(r.assessment[0].usable&&n.recovery>=n.config.recovery_samples&&(n.config.return_mode==VCLP_FN_RETURN_AUTO||allow))chosen=0;
  else if(r.assessment[1].usable)chosen=1;
 }else if(r.assessment[0].usable)chosen=0;else if(r.assessment[1].usable)chosen=1;
 if(chosen<2){r.kind=chosen+1;r.has_value=1;r.selected=*a[chosen];r.effective_quality=(uint8_t)(r.assessment[chosen].quality|(chosen==1?VCLP_FN_Q_SUBSTITUTED:0));r.source_time_known=r.assessment[chosen].age_known;n.active=r.kind;n.primary_blocked=(uint32_t)(chosen==1);
  /* Never renew source time or replace the held cache with synthetic data. */
  if(fresh[chosen]||!n.held_valid||!same_source(&n.held.meta,&a[chosen]->meta)||n.held.meta.source_seq!=a[chosen]->meta.source_seq){n.held=*a[chosen];n.held_valid=1;n.held_quality=r.effective_quality;}
 }else{
  if((n.config.policy==VCLP_FN_FALLBACK_HOLD||n.config.policy==VCLP_FN_FALLBACK_HOLD_THEN_SUBSTITUTE)&&n.held_valid){
   vclp_fn_quality_view_t v;rc=vclp_fn_quality_assess(&n.held.meta,c,n.config.unit_id,n.config.max_age_ns,n.config.reject_mask,&v);if(rc)return rc;
   if(v.age_known&&v.age_ns<=n.config.hold_age_ns){r.kind=VCLP_FN_SELECTION_HELD;r.has_value=1;r.selected=n.held;r.source_time_known=1;r.effective_quality=(uint8_t)(v.quality|n.held_quality|VCLP_FN_Q_SUBSTITUTED);}
  }
  if(!r.has_value&&(n.config.policy==VCLP_FN_FALLBACK_SUBSTITUTE||n.config.policy==VCLP_FN_FALLBACK_HOLD_THEN_SUBSTITUTE)){r.kind=VCLP_FN_SELECTION_SUBSTITUTE;r.has_value=1;r.selected.value=n.config.substitute;r.selected.meta.unit_id=n.config.unit_id;r.effective_quality=VCLP_FN_Q_VALID|VCLP_FN_Q_SUBSTITUTED;}
 }
 r.transition=(uint8_t)(r.kind!=r.previous_kind);n.last_kind=r.kind;*s=n;*out=r;return OK;
}
static int L(monitor_config)(const K(monitor_config) *c){
 if(!c)return ARG;
 if(!isfinite(c->trip_lo)||!isfinite(c->trip_hi)||!isfinite(c->recover_lo)||!isfinite(c->recover_hi)||!isfinite(c->max_rate)||!isfinite(c->stuck_tolerance))return NF;
 if(c->trip_lo>c->recover_lo||c->recover_lo>c->recover_hi||c->recover_hi>c->trip_hi||c->max_rate<0||c->stuck_tolerance<0||!c->min_dt_ns||!c->bad_samples||!c->good_samples||!c->source_id||!c->unit_id||!mask_ok(c->reject_mask))return DOM;
 return OK;
}
vclp_fn_status_t F(monitor_init)(K(monitor) *s,const K(monitor_config) *c){if(!s||!c||overlap(s,sizeof *s,c,sizeof *c))return ARG;int rc=L(monitor_config)(c);if(rc)return rc;K(monitor)n={0};n.config=*c;n.initialized=1;*s=n;return OK;}
vclp_fn_status_t F(monitor_reset)(K(monitor) *s){if(!s)return ARG;int rc=marker(s->initialized);if(rc)return rc;K(monitor_config)c=s->config;return F(monitor_init)(s,&c);}
vclp_fn_status_t F(monitor_reconfigure)(K(monitor) *s,const K(monitor_config) *c){if(!s)return ARG;int rc=marker(s->initialized);return rc?rc:F(monitor_init)(s,c);}
vclp_fn_status_t F(monitor_step)(K(monitor) *s,const K(observation) *a,const vclp_fn_quality_clock_t *c,uint32_t allow,K(monitor_result) *out){
 if(!s||!a||!c||!out||overlap(s,sizeof *s,out,sizeof *out)||overlap(s,sizeof *s,a,sizeof *a)||overlap(s,sizeof *s,c,sizeof *c)||overlap(out,sizeof *out,a,sizeof *a)||overlap(out,sizeof *out,c,sizeof *c))return ARG;
 int rc=marker(s->initialized);if(rc)return rc;rc=L(monitor_config)(&s->config);if(rc)return rc;if(allow>1)return DOM;
 K(monitor)n=*s;K(monitor_result)r={0};
 if(!clock_ok(c))return DOM;
 if(n.clock.known&&c->known&&n.clock.domain==c->domain&&n.clock.epoch==c->epoch&&c->now_ns<n.clock.now_ns)return DOM;
 if(!c->known||!n.clock.known||n.clock.domain!=c->domain||n.clock.epoch!=c->epoch){memset(&n.history,0,sizeof n.history);n.valid=0;n.bad=n.good=n.anchor_valid=0;n.range_bad=n.rate_bad=n.stuck=0;}
 n.clock=*c;K(source_history)prev=n.history;
 rc=F(observation_assess)(a,c,n.config.unit_id,n.config.max_age_ns,n.config.reject_mask,&r.assessment);if(rc)return rc;
 int fresh,boundary;L(track)(&n.history,a,&r.assessment,n.config.source_id,n.config.reject_mask,&fresh,&boundary);r.fresh=(uint8_t)fresh;
 if(boundary||!r.assessment.usable){n.valid=0;n.bad=n.good=n.anchor_valid=0;n.range_bad=n.rate_bad=n.stuck=0;}
 else if(fresh){
  T lo=n.valid?n.config.trip_lo:n.config.recover_lo,hi=n.valid?n.config.trip_hi:n.config.recover_hi;
  r.range_bad=(uint8_t)(a->value<lo||a->value>hi);
  if(prev.seen&&prev.accepted&&same_source(&prev.observation.meta,&a->meta)&&a->meta.source_ns>=prev.observation.meta.source_ns){
   uint64_t dt=a->meta.source_ns-prev.observation.meta.source_ns;
   if(dt<n.config.min_dt_ns)r.rate_bad=1;
   else {double diff=fabs((double)a->value-(double)prev.observation.value);double rate=diff/((double)dt*1e-9);r.rate_bad=(uint8_t)(!isfinite(rate)||rate>(double)n.config.max_rate);}
  }
  if(!n.anchor_valid||a->meta.source_ns<n.anchor_ns||ABS(a->value-n.anchor)>n.config.stuck_tolerance){n.anchor=a->value;n.anchor_ns=a->meta.source_ns;n.anchor_valid=1;}
  r.stuck=(uint8_t)(n.config.stuck_ns!=0&&a->meta.source_ns-n.anchor_ns>=n.config.stuck_ns);
  n.range_bad=r.range_bad;n.rate_bad=r.rate_bad;n.stuck=r.stuck;
  if(r.range_bad||r.rate_bad||r.stuck){n.good=0;n.bad=inc_to(n.bad,n.config.bad_samples);if(n.bad>=n.config.bad_samples)n.valid=0;}
  else{n.bad=0;n.good=inc_to(n.good,n.config.good_samples);if(allow&&n.good>=n.config.good_samples)n.valid=1;}
 }
 r.range_bad=n.range_bad;r.rate_bad=n.rate_bad;r.stuck=n.stuck;
 if(r.range_bad||r.rate_bad||r.stuck)r.assessment.quality|=VCLP_FN_Q_RANGE;
 r.valid=(uint8_t)n.valid;r.changed=(uint8_t)(n.valid!=s->valid);*s=n;*out=r;return OK;
}
static int L(pair)(const K(observation)*a,const K(observation)*b,uint64_t skew,T tol){
 return a->meta.source_id!=b->meta.source_id&&diff_ns(a->meta.source_ns,b->meta.source_ns)<=skew&&ABS(a->value-b->value)<=tol;
}
vclp_fn_status_t F(disagreement)(const K(observation)*a,const K(observation)*b,const vclp_fn_quality_clock_t *c,uint32_t unit,uint64_t age,uint64_t skew,uint8_t reject,T tol,uint8_t *comparable,uint8_t *disagree){
 if(!a||!b||!c||!comparable||!disagree||comparable==disagree)return ARG;
 if(overlap(comparable,1,a,sizeof *a)||overlap(comparable,1,b,sizeof *b)||overlap(comparable,1,c,sizeof *c)||overlap(disagree,1,a,sizeof *a)||overlap(disagree,1,b,sizeof *b)||overlap(disagree,1,c,sizeof *c))return ARG;
 if(!isfinite(tol))return NF;
 if(tol<0)return DOM;
 vclp_fn_quality_view_t va,vb;int rc=F(observation_assess)(a,c,unit,age,reject,&va);if(rc)return rc;rc=F(observation_assess)(b,c,unit,age,reject,&vb);if(rc)return rc;
 uint8_t v=(uint8_t)(va.usable&&vb.usable&&a->meta.source_id!=b->meta.source_id&&diff_ns(a->meta.source_ns,b->meta.source_ns)<=skew);
 *comparable=v;*disagree=(uint8_t)(v&&!L(pair)(a,b,skew,tol));return OK;
}
vclp_fn_status_t F(vote)(const K(observation)*a,uint32_t count,const vclp_fn_quality_clock_t *c,uint32_t unit,uint64_t age,uint64_t skew,uint8_t reject,T tol,K(vote)*out){
 if(!a||!c||!out)return ARG;
 if(count<3||count>VCLP_FN_VOTE_MAX_SENSORS)return DOM;
 if(overlap(out,sizeof *out,a,count*sizeof *a)||overlap(out,sizeof *out,c,sizeof *c))return ARG;
 if(!isfinite(tol))return NF;
 if(tol<0)return DOM;
 K(vote)r={0};vclp_fn_quality_view_t views[VCLP_FN_VOTE_MAX_SENSORS];uint32_t pairs[VCLP_FN_VOTE_MAX_SENSORS]={0};
 for(uint32_t i=0;i<count;++i){vclp_fn_quality_view_t v;int rc=F(observation_assess)(&a[i],c,unit,age,reject,&v);if(rc)return rc;views[i]=v;if(v.usable)r.eligible_mask|=1u<<i;
  for(uint32_t j=0;j<i;++j)if(a[i].meta.received&&a[j].meta.received&&a[i].meta.source_id!=0&&a[i].meta.source_id==a[j].meta.source_id)return DOM;
 }
 for(uint32_t i=0;i<count;++i)for(uint32_t j=0;j<count;++j)if(i!=j&&(r.eligible_mask&(1u<<i))&&(r.eligible_mask&(1u<<j))&&L(pair)(&a[i],&a[j],skew,tol))pairs[i]|=1u<<j;
 uint32_t best=0,best_count=0,tie=0;
 for(uint32_t m=1;m<(1u<<count);++m){if(m&~r.eligible_mask)continue;uint32_t n=0;int clique=1;
  for(uint32_t i=0;i<count;++i)if(m&(1u<<i)){++n;if((m&~(1u<<i))&~pairs[i])clique=0;}
  if(!clique||n<=count/2)continue;
  if(n>best_count){best=m;best_count=n;tie=0;}else if(n==best_count)tie=1;
 }
 if(best&&!tie){/* Pick lower median actual observation; tie-break by index. */
  for(uint32_t i=0;i<count;++i)if(best&(1u<<i)){uint32_t rank=0;for(uint32_t j=0;j<count;++j)if((best&(1u<<j))&&(a[j].value<a[i].value||(a[j].value==a[i].value&&j<i)))++rank;if(rank==(best_count-1)/2){r.index=i;r.selected=a[i];break;}}
  r.has_value=1;r.member_mask=best;r.effective_quality=views[r.index].quality;
 }
 *out=r;return OK;
}
#undef CAT_I
#undef CAT
#undef F
#undef K
#undef L
#undef OK
#undef ARG
#undef DOM
#undef NF
#undef OV
