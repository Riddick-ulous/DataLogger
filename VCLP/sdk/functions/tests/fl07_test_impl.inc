#define CAT_I(a,b) a##b
#define CAT(a,b) CAT_I(a,b)
#define F(n) CAT(vclp_fn_##n##_,S)
#define K(n) CAT(CAT(vclp_fn_##n##_,S),_t)
#define L(n) CAT(n##_,S)
#define OK VCLP_FN_OK
static K(observation) L(sample)(uint32_t id,uint32_t seq,uint64_t time,T x,uint8_t q){K(observation)a={0};a.value=x;a.meta=(vclp_fn_observation_meta_t){.source_ns=time,.source_seq=seq,.epoch=1,.generation=1,.domain=1,.source_id=id,.unit_id=9,.quality=q,.received=1};return a;}
static void L(lookup)(void){
 T x[]={0,2,6},y[]={10,14},v[]={0,4,8},m[]={0,4,8,8,20,28},out=-100;
 K(lookup)t={3,0,x,NULL,v,VCLP_FN_REJECT,VCLP_FN_REJECT};
 CHECK(F(lookup_eval)(&t,4,0,&out)==OK&&out==6);
 CHECK(F(lookup_eval)(&t,-1,0,&out)==VCLP_FN_DOMAIN&&out==6);
 t.px=VCLP_FN_CLAMP;CHECK(F(lookup_eval)(&t,8,0,&out)==OK&&out==8);
 t.px=VCLP_FN_LOOKUP_EXTRAPOLATE;CHECK(F(lookup_eval)(&t,-1,0,&out)==OK&&out==-2);
 t.ny=2;t.y=y;t.values=m;t.py=VCLP_FN_CLAMP;
 CHECK(F(lookup_eval)(&t,1,11,&out)==OK&&out==5);
 CHECK(F(lookup_eval)(&t,8,20,&out)==OK&&out==32);
 t.nx=1;t.ny=0;t.y=NULL;t.py=VCLP_FN_REJECT;t.values=v;t.px=VCLP_FN_CLAMP;
 CHECK(F(lookup_eval)(&t,100,0,&out)==OK&&out==0);
 t.px=VCLP_FN_LOOKUP_EXTRAPOLATE;CHECK(F(lookup_validate)(&t)==VCLP_FN_DOMAIN);
 T ax[64],vals[4096];for(unsigned i=0;i<64;i++)ax[i]=(T)i;for(unsigned i=0;i<64;i++)for(unsigned j=0;j<64;j++)vals[i*64+j]=(T)(i+2*j);
 t=(K(lookup)){64,64,ax,ax,vals,VCLP_FN_CLAMP,VCLP_FN_CLAMP};CHECK(F(lookup_eval)(&t,(T)62.5,(T)12.5,&out)==OK&&out==(T)137.5);
 vals[4095]=(T)NAN;CHECK(F(lookup_eval)(&t,0,0,&out)==VCLP_FN_NONFINITE&&out==(T)137.5);
 CHECK(F(gain_offset)(0,2,3,&out)==OK&&out==3);
}
static void L(quality)(void){
 vclp_fn_quality_clock_t c={.now_ns=UINT64_MAX,.domain=1,.epoch=1,.known=1};
 K(observation)a=L(sample)(1,UINT32_MAX,UINT64_MAX-7,0,VCLP_FN_Q_VALID);vclp_fn_quality_view_t r;
 CHECK(F(observation_assess)(&a,&c,9,7,VCLP_FN_Q_GAP,&r)==OK&&r.usable&&r.age_known&&r.age_ns==7);
 CHECK(F(observation_assess)(&a,&c,9,6,0,&r)==OK&&!r.usable&&(r.quality&VCLP_FN_Q_STALE));
 a.meta.quality|=VCLP_FN_Q_GAP;CHECK(F(observation_assess)(&a,&c,9,7,0,&r)==OK&&r.usable);
 CHECK(F(observation_assess)(&a,&c,9,7,VCLP_FN_Q_GAP,&r)==OK&&!r.usable);
 a.meta.quality=VCLP_FN_Q_VALID|VCLP_FN_Q_RESERVED;CHECK(F(observation_assess)(&a,&c,9,7,0,&r)==OK&&!r.usable);
 a.meta.quality=VCLP_FN_Q_VALID;a.value=(T)NAN;CHECK(F(observation_assess)(&a,&c,9,7,0,&r)==OK&&!r.usable&&(r.quality&VCLP_FN_Q_RANGE));
 a.value=0;c.domain=2;CHECK(F(observation_assess)(&a,&c,9,7,0,&r)==OK&&!r.age_known&&(r.quality&VCLP_FN_Q_TIME_UNCERTAIN));
 c.domain=1;c.now_ns=UINT64_MAX-8;CHECK(F(observation_assess)(&a,&c,9,7,0,&r)==OK&&!r.age_known);
 a.meta.received=0;CHECK(F(observation_assess)(&a,&c,9,7,0,&r)==OK&&!r.usable&&!r.age_known&&!(r.quality&VCLP_FN_Q_VALID));
}
static K(fallback_config) L(config)(void){K(fallback_config)c={0};c.source[0]=1;c.source[1]=2;c.unit_id=9;c.max_age_ns=10;c.hold_age_ns=20;c.recovery_samples=2;c.policy=VCLP_FN_FALLBACK_HOLD_THEN_SUBSTITUTE;c.return_mode=VCLP_FN_RETURN_CONTROLLED;c.reject_mask=VCLP_FN_Q_GAP|VCLP_FN_Q_RANGE;c.substitute=-99;return c;}
static void L(fallback)(void){
 K(fallback_config)c=L(config)();K(fallback)s={0};K(selection)r;K(observation)p={0},q={0};vclp_fn_quality_clock_t clk={.domain=1,.epoch=1,.known=1};
 CHECK(F(fallback_init)(&s,&c)==OK);
 #define STEP(allow) CHECK(F(fallback_step)(&s,&p,&q,&clk,allow,&r)==OK)
 STEP(0);CHECK(r.kind==VCLP_FN_SELECTION_SUBSTITUTE&&r.has_value&&!r.source_time_known&&r.selected.value==-99&&(r.effective_quality&VCLP_FN_Q_SUBSTITUTED));
 p=L(sample)(1,UINT32_MAX,0,0,VCLP_FN_Q_VALID);STEP(0);CHECK(r.kind==1&&r.selected.value==0&&r.source_time_known&&r.original[0].meta.quality==1);
 clk.now_ns=11;STEP(0);CHECK(r.kind==3&&r.selected.meta.source_ns==0&&(r.effective_quality&VCLP_FN_Q_STALE)&&(r.effective_quality&VCLP_FN_Q_SUBSTITUTED));
 clk.now_ns=20;STEP(0);CHECK(r.kind==3);clk.now_ns=21;STEP(0);CHECK(r.kind==4);
 q=L(sample)(2,1,21,5,VCLP_FN_Q_VALID);STEP(0);CHECK(r.kind==2&&(r.effective_quality&VCLP_FN_Q_SUBSTITUTED)&&r.selected.meta.quality==1);
 clk.now_ns=22;p=L(sample)(1,0,22,6,VCLP_FN_Q_VALID);STEP(0);CHECK(r.kind==2&&s.recovery==1);STEP(1);CHECK(r.kind==2&&s.recovery==1);
 clk.now_ns=23;p=L(sample)(1,1,23,7,VCLP_FN_Q_VALID);STEP(0);CHECK(r.kind==2&&s.recovery==2);STEP(1);CHECK(r.kind==1&&r.transition&&r.previous_kind==2);
 p.meta.quality|=VCLP_FN_Q_SOURCE_RESET;p.meta.source_seq=0;q.meta.received=0;STEP(1);CHECK(r.kind==4&&!s.held_valid);
 clk.now_ns=24;p=L(sample)(1,1,24,8,VCLP_FN_Q_VALID);STEP(1);CHECK(r.kind==4);clk.now_ns=25;p=L(sample)(1,2,25,8,VCLP_FN_Q_VALID);STEP(1);CHECK(r.kind==1&&r.selected.value==8);
 p.meta.unit_id=10;STEP(1);CHECK(r.kind==4&&!s.held_valid);
 p=L(sample)(1,5,25,9,VCLP_FN_Q_VALID);p.meta.epoch=2;clk.epoch=2;STEP(1);CHECK(r.kind==1&&r.selected.meta.epoch==2);
 clk.known=0;STEP(1);CHECK(r.kind==4&&!r.source_time_known&&!s.held_valid);
 CHECK(F(fallback_reset)(&s)==OK);c.policy=VCLP_FN_FALLBACK_REJECT;CHECK(F(fallback_reconfigure)(&s,&c)==OK);STEP(1);CHECK(r.kind==0&&!r.has_value);
 #undef STEP
}
static void L(monitor)(void){
 K(monitor_config)c={.trip_lo=-10,.trip_hi=10,.recover_lo=-8,.recover_hi=8,.max_rate=(T)1e10,.stuck_tolerance=(T)0.1,.min_dt_ns=1,.stuck_ns=5,.max_age_ns=10,.bad_samples=2,.good_samples=2,.source_id=1,.unit_id=9,.reject_mask=VCLP_FN_Q_GAP};
 K(monitor)s={0};K(monitor_result)r;vclp_fn_quality_clock_t clk={.domain=1,.epoch=1,.known=1};K(observation)a=L(sample)(1,1,0,0,VCLP_FN_Q_VALID);
 CHECK(F(monitor_init)(&s,&c)==OK);
 #define MON(allow) CHECK(F(monitor_step)(&s,&a,&clk,allow,&r)==OK)
 MON(1);CHECK(!r.valid&&r.fresh);MON(1);CHECK(!r.valid&&!r.fresh);
 clk.now_ns=1;a=L(sample)(1,2,1,1,VCLP_FN_Q_VALID);MON(1);CHECK(r.valid&&r.changed);
 clk.now_ns=2;a=L(sample)(1,3,2,11,VCLP_FN_Q_VALID);MON(1);CHECK(r.range_bad&&r.valid);MON(1);CHECK(r.range_bad&&r.valid&&!r.fresh);
 clk.now_ns=3;a=L(sample)(1,4,3,11,VCLP_FN_Q_VALID);MON(1);CHECK(!r.valid&&r.changed);
 clk.now_ns=4;a=L(sample)(1,5,4,9,VCLP_FN_Q_VALID);MON(1);CHECK(!r.valid&&r.range_bad);
 clk.now_ns=5;a=L(sample)(1,6,5,7,VCLP_FN_Q_VALID);MON(0);CHECK(!r.valid);clk.now_ns=6;a=L(sample)(1,7,6,7,VCLP_FN_Q_VALID);MON(0);CHECK(!r.valid&&s.good==2);MON(1);CHECK(!r.valid);
 clk.now_ns=7;a=L(sample)(1,8,7,7,VCLP_FN_Q_VALID);MON(1);CHECK(r.valid);
 clk.now_ns=10;a=L(sample)(1,9,10,7,VCLP_FN_Q_VALID);MON(1);CHECK(r.stuck&&r.valid);clk.now_ns=11;a=L(sample)(1,10,11,7,VCLP_FN_Q_VALID);MON(1);CHECK(r.stuck&&!r.valid);
 clk.now_ns=12;a=L(sample)(1,11,12,100,VCLP_FN_Q_VALID);MON(1);CHECK(r.rate_bad&&!r.valid);
 a.meta.received=0;MON(1);CHECK(!r.valid&&!r.fresh);
 CHECK(F(monitor_reset)(&s)==OK);c.stuck_ns=0;CHECK(F(monitor_reconfigure)(&s,&c)==OK);
 #undef MON
}
static void L(vote)(void){
 K(observation)a[5];vclp_fn_quality_clock_t clk={.domain=1,.epoch=1,.known=1,.now_ns=10};K(vote)r;uint8_t comparable,disagree;
 for(uint32_t i=0;i<5;i++)a[i]=L(sample)(i+1,1,10,(T)(i+1),VCLP_FN_Q_VALID);
 CHECK(F(vote)(a,3,&clk,9,0,0,0,1,&r)==OK&&!r.has_value); /* two overlapping tied cliques */
 a[2].value=100;CHECK(F(vote)(a,3,&clk,9,0,0,0,1,&r)==OK&&r.has_value&&r.member_mask==3&&r.selected.meta.source_id==1);
 CHECK(F(disagreement)(&a[0],&a[2],&clk,9,0,0,0,1,&comparable,&disagree)==OK&&comparable&&disagree);
 a[1].meta.received=0;CHECK(F(vote)(a,3,&clk,9,0,0,0,1,&r)==OK&&!r.has_value);
 a[1]=L(sample)(2,1,10,1,VCLP_FN_Q_VALID);a[2].value=1;a[3].value=100;a[4].value=100;
 CHECK(F(vote)(a,5,&clk,9,0,0,0,0,&r)==OK&&r.has_value&&r.member_mask==7&&r.selected.meta.source_id==2);
 a[1].meta.source_ns=9;CHECK(F(vote)(a,5,&clk,9,1,0,0,0,&r)==OK&&!r.has_value);
 a[2].meta.unit_id=2;CHECK(F(disagreement)(&a[0],&a[2],&clk,9,1,1,0,0,&comparable,&disagree)==OK&&!comparable&&!disagree);
}
static void L(errors)(void){
 K(fallback_config)c=L(config)();K(fallback)s={0},copy;K(selection)r,old;memset(&r,0x55,sizeof r);old=r;
 K(observation)p=L(sample)(1,1,10,1,VCLP_FN_Q_VALID),q=L(sample)(2,1,10,2,VCLP_FN_Q_VALID);vclp_fn_quality_clock_t clk={.domain=1,.epoch=1,.known=1,.now_ns=10};
 CHECK(F(fallback_step)(&s,&p,&q,&clk,1,&r)==VCLP_FN_NOT_INITIALIZED&&memcmp(&r,&old,sizeof r)==0);
 CHECK(F(fallback_init)(&s,&c)==OK);CHECK(F(fallback_step)(&s,&p,&q,&clk,1,&r)==OK);copy=s;old=r;
 clk.now_ns=9;CHECK(F(fallback_step)(&s,&p,&q,&clk,1,&r)==VCLP_FN_DOMAIN&&memcmp(&s,&copy,sizeof s)==0&&memcmp(&r,&old,sizeof r)==0);
 clk.now_ns=10;q.meta.received=2;CHECK(F(fallback_step)(&s,&p,&q,&clk,1,&r)==VCLP_FN_DOMAIN&&memcmp(&s,&copy,sizeof s)==0&&memcmp(&r,&old,sizeof r)==0);
 c.substitute=(T)INFINITY;CHECK(F(fallback_reconfigure)(&s,&c)==VCLP_FN_NONFINITE&&memcmp(&s,&copy,sizeof s)==0);
 K(fallback)s2={0};c=L(config)();CHECK(F(fallback_init)(&s2,&c)==OK);CHECK(F(fallback_reset)(&s2)==OK&&memcmp(&s,&copy,sizeof s)==0);
 T ax[]={0,1},v[]={-MAX_T,MAX_T},out=3;K(lookup)t={2,0,ax,NULL,v,VCLP_FN_LOOKUP_EXTRAPOLATE,VCLP_FN_REJECT};
 CHECK(F(lookup_eval)(&t,2,0,&out)==VCLP_FN_OVERFLOW&&out==3);
 CHECK(F(lookup_eval)(&t,0,0,&v[1])==VCLP_FN_INVALID_ARGUMENT&&v[1]==MAX_T);
 ax[1]=0;CHECK(F(lookup_eval)(&t,0,0,&out)==VCLP_FN_DOMAIN&&out==3);
}
/* Streaming protocol for independent Python reference. Each fresh observation
 * has caller-controlled received/quality/epoch/sequence/time, no hidden clocks. */
static void L(probe)(void){
 K(fallback_config)c=L(config)();c.return_mode=VCLP_FN_RETURN_AUTO;K(fallback)s={0};CHECK(F(fallback_init)(&s,&c)==OK);
 char op;while(scanf(" %c",&op)==1){
  if(op=='L'){double x,y;unsigned px,py;CHECK(scanf("%lf %lf %u %u",&x,&y,&px,&py)==4);T ax[]={-2,0,5},ay[]={-4,2},v[]={-8,-2,13,4,10,25},out=0;K(lookup)t={3,2,ax,ay,v,px,py};int rc=F(lookup_eval)(&t,(T)x,(T)y,&out);printf("L %d %.17g\n",rc,(double)out);}
  else if(op=='F'){uint64_t time;unsigned ps,qs,pq,qq,pr,qr;double pv,qv;CHECK(scanf("%" SCNu64 " %u %u %u %u %u %u %lf %lf",&time,&ps,&qs,&pq,&qq,&pr,&qr,&pv,&qv)==9);K(observation)p=L(sample)(1,ps,time,(T)pv,(uint8_t)pq),q=L(sample)(2,qs,time,(T)qv,(uint8_t)qq);p.meta.received=(uint8_t)pr;q.meta.received=(uint8_t)qr;vclp_fn_quality_clock_t clk={.now_ns=time,.domain=1,.epoch=1,.known=1};K(selection)r;int rc=F(fallback_step)(&s,&p,&q,&clk,1,&r);CHECK(rc==OK);printf("F %u %u %.17g %" PRIu64 " %u %u\n",r.kind,r.has_value,(double)r.selected.value,r.selected.meta.source_ns,r.effective_quality,s.recovery);}
  else CHECK(0);
 }
}
#undef CAT_I
#undef CAT
#undef F
#undef K
#undef L
#undef OK
