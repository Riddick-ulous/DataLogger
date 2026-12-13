#define CAT0(a,b) a##b
#define CAT(a,b) CAT0(a,b)
#define F(a) CAT(a,S)
#define API(a) F(vclp_fn_##a##_)
#define TYPE(a) CAT(API(a),_t)
#define STATE TYPE(kf)
#define WORK TYPE(kf_workspace)
#define AB TYPE(ab)
#define TOL(n) (16.0*(double)EPS*(n))
#define PSD_TOL(n) (32.0*DBL_EPSILON*(n))
static vclp_fn_status_t F(load_)(const T *a,unsigned n,double *o){if(!a){return BAD;}for(unsigned i=0;i<n;++i){if(!isfinite(a[i])){return NF;}o[i]=(double)a[i];}return OK;}
static vclp_fn_status_t F(store_)(const double *a,unsigned n,T *o){for(unsigned i=0;i<n;++i)if(!isfinite(a[i])||fabs(a[i])>(double)MAXVAL){return OV;}for(unsigned i=0;i<n;++i)o[i]=(T)a[i];return OK;}
/* Output can alias input: computation and validation precede the sole write. */
vclp_fn_status_t API(mat_mul)(uint32_t r,uint32_t k,uint32_t c,const T *a,const T *b,T *out){double x[64],y[64],z[64];
    if(!out){return BAD;}
    if(!dim(r)||!dim(k)||!dim(c)){return DOM;}TRY(F(load_)(a,r*k,x));TRY(F(load_)(b,k*c,y));mm(r,k,c,x,y,z);return F(store_)(z,r*c,out);}
vclp_fn_status_t API(mat_transpose)(uint32_t r,uint32_t c,const T *a,T *out){double x[64],z[64];
    if(!out){return BAD;}
    if(!dim(r)||!dim(c)){return DOM;}TRY(F(load_)(a,r*c,x));for(unsigned i=0;i<r;++i)for(unsigned j=0;j<c;++j)z[j*r+i]=x[i*c+j];return F(store_)(z,r*c,out);}
vclp_fn_status_t API(mat_add)(uint32_t r,uint32_t c,const T *a,const T *b,T *out){double x[64],y[64];
    if(!out){return BAD;}
    if(!dim(r)||!dim(c)){return DOM;}TRY(F(load_)(a,r*c,x));TRY(F(load_)(b,r*c,y));for(unsigned i=0;i<r*c;++i)x[i]+=y[i];return F(store_)(x,r*c,out);}
vclp_fn_status_t API(mat_gram)(uint32_t r,uint32_t c,const T *a,T *out){double x[64],z[64];
    if(!out){return BAD;}
    if(!dim(r)||!dim(c)){return DOM;}TRY(F(load_)(a,r*c,x));mmt(r,c,r,x,x,z,1);return F(store_)(z,r*r,out);}
vclp_fn_status_t API(vec_dot)(uint32_t n,const T *a,const T *b,T *out){
    if(!a||!b||!out){return BAD;}
    if(!dim(n)){return DOM;}
    double sum=0;
    for(unsigned i=0;i<n;++i){if(!isfinite(a[i])||!isfinite(b[i])){return NF;}sum+=(double)a[i]*b[i];}
    return F(store_)(&sum,1,out);
}
vclp_fn_status_t API(vec_norm)(uint32_t n,const T *a,T *out){
    if(!a||!out){return BAD;}
    if(!dim(n)){return DOM;}
    double scale=0,sum=0;
    for(unsigned i=0;i<n;++i){if(!isfinite(a[i])){return NF;}if(fabs((double)a[i])>scale)scale=fabs((double)a[i]);}
    if(scale>0){for(unsigned i=0;i<n;++i){double v=(double)a[i]/scale;sum+=v*v;}}
    double result=scale*sqrt(sum);return F(store_)(&result,1,out);
}
vclp_fn_status_t API(cov_validate)(uint32_t n,const T *p){double a[64];
    if(!dim(n)){return DOM;}TRY(F(load_)(p,n*n,a));return psd(n,a,PSD_TOL(n));}
vclp_fn_status_t API(cholesky)(uint32_t n,const T *a,T *lower){double x[64],l[64];
    if(!lower){return BAD;}
    if(!dim(n)){return DOM;}TRY(F(load_)(a,n*n,x));TRY(chol(n,x,l,TOL(n)));return F(store_)(l,n*n,lower);}
vclp_fn_status_t API(tri_solve)(uint32_t n,uint32_t trans,const T *lower,const T *b,T *out){double l[64],v[8],x[8];
    if(!out){return BAD;}
    if(!dim(n)||trans>1){return DOM;}TRY(F(load_)(lower,n*n,l));TRY(F(load_)(b,n,v));for(unsigned i=0;i<n;++i)for(unsigned j=i+1;j<n;++j)if(l[i*n+j]!=0){return DOM;}TRY(tri(n,trans,l,v,x));return F(store_)(x,n,out);}
/* Constant-velocity model with continuous white acceleration spectral density. */
vclp_fn_status_t API(cv_model)(T dt,T acceleration_psd,T *f,T *q){
    if(!f||!q||overlap(f,4*sizeof(T),q,4*sizeof(T))){return BAD;}
    if(!isfinite(dt)||!isfinite(acceleration_psd)){return NF;}
    if(dt<=0||acceleration_psd<0){return DOM;}
    double d=dt, v=(double)acceleration_psd*d, off=v*(d/2), pos=off*(d*(2.0/3.0));
    double a[4]={1,d,0,1},b[4]={pos,off,off,v}; T ft[4],qt[4];
    TRY(F(store_)(a,4,ft));TRY(F(store_)(b,4,qt));TRY(API(cov_validate)(2,qt));
    memcpy(f,ft,sizeof(ft));memcpy(q,qt,sizeof(qt));return OK;
}
static vclp_fn_status_t F(state_)(const STATE *s){if(!s){return BAD;}
    if(s->initialized!=1){return s->initialized?DOM:NI;}
    if(!dim(s->n)){return DOM;}for(unsigned i=0;i<s->n;++i)if(!isfinite(s->x[i])){return NF;}return API(cov_validate)(s->n,s->p);}
vclp_fn_status_t API(kf_init)(STATE *s,uint32_t n,uint64_t epoch,const T *x,const T *p){STATE t={0};double v[8];
    if(!s||!x||!p){return BAD;}
    if(!dim(n)){return DOM;}TRY(F(load_)(x,n,v));TRY(API(cov_validate)(n,p));t.n=n;t.epoch=epoch;t.initialized=1;memcpy(t.x,x,n*sizeof(T));memcpy(t.p,p,n*n*sizeof(T));*s=t;return OK;}
static vclp_fn_status_t F(commit_cov_)(STATE *t,const double *p){unsigned n=t->n;TRY(F(store_)(p,n*n,t->p));vclp_fn_status_t rc=API(cov_validate)(n,t->p);return rc==DOM?VCLP_FN_EST_COVARIANCE:rc;}
vclp_fn_status_t API(kf_predict)(STATE *s,uint64_t epoch,const T *f,const T *q,const T *model,vclp_fn_kf_scratch_t *scratch){
    TRY(F(state_)(s));unsigned n=s->n;
    if(epoch<=s->epoch){return DOM;}
    if(!scratch||!f||!q){return BAD;}
    if(overlap(scratch,sizeof(*scratch),s,sizeof(*s))||overlap(scratch,sizeof(*scratch),f,n*n*sizeof(T))||overlap(scratch,sizeof(*scratch),q,n*n*sizeof(T))||(model&&overlap(scratch,sizeof(*scratch),model,n*sizeof(T)))){return BAD;}
    double *a=scratch->a,*noise=scratch->noise,*p=scratch->p,*tmp=scratch->tmp,*next=scratch->next,*x=scratch->x,*y=scratch->y;STATE t=*s;
    TRY(F(load_)(f,n*n,a));TRY(F(load_)(q,n*n,noise));TRY(psd(n,noise,PSD_TOL(n)));TRY(F(load_)(s->p,n*n,p));
    if(model){TRY(F(load_)(model,n,y));}else{TRY(F(load_)(s->x,n,x));mm(n,n,1,a,x,y);}
    mm(n,n,n,a,p,tmp);mmt(n,n,n,tmp,a,next,1);for(unsigned i=0;i<n*n;++i)next[i]+=noise[i];
    TRY(F(store_)(y,n,t.x));TRY(F(commit_cov_)(&t,next));t.epoch=epoch;*s=t;return OK;
}
vclp_fn_status_t API(kf_correct)(STATE *s,uint64_t epoch,uint32_t m,const T *h,const T *r,const T *z,const T *model,T gate,WORK *w,vclp_fn_kf_scratch_t *scratch){
    TRY(F(state_)(s));unsigned n=s->n;
    if(epoch!=s->epoch){return DOM;}
    if(m==0&&!z){return VCLP_FN_EST_MISSING;}
    if(!w||!h||!r||!z){return BAD;}
    if(m<1||m>M){return DOM;}
    if(overlap(s,sizeof(*s),w,sizeof(*w))){return BAD;}
    if(!isfinite(gate)){return NF;}
    if(gate<0){return DOM;}
    if(!scratch){return BAD;}
    if(overlap(scratch,sizeof(*scratch),s,sizeof(*s))||overlap(scratch,sizeof(*scratch),w,sizeof(*w))||overlap(scratch,sizeof(*scratch),h,m*n*sizeof(T))||overlap(scratch,sizeof(*scratch),r,m*m*sizeof(T))||overlap(scratch,sizeof(*scratch),z,m*sizeof(T))||(model&&overlap(scratch,sizeof(*scratch),model,m*sizeof(T)))){return BAD;}
    double *p=scratch->p,*a=scratch->a,*noise=scratch->noise,*x=scratch->x,*v=scratch->v,*hx=scratch->hx,*ph=scratch->ph,*sv=scratch->sv,*l=scratch->l,*g=scratch->g,*sol=scratch->sol,nis=0;
    STATE t=*s;WORK d={0};
    TRY(F(load_)(s->p,n*n,p));TRY(F(load_)(s->x,n,x));TRY(F(load_)(h,m*n,a));TRY(F(load_)(r,m*m,noise));TRY(psd(m,noise,PSD_TOL(m)));TRY(F(load_)(z,m,v));
    if(model){TRY(F(load_)(model,m,hx));}else mm(m,n,1,a,x,hx);
    for(unsigned i=0;i<m;++i)v[i]-=hx[i];
    if(!finite_array(v,m)){return OV;}
    mmt(n,n,m,p,a,ph,0);mm(m,n,m,a,ph,sv);
    /* Explicit symmetric construction: compute lower triangle once and mirror. */
    for(unsigned i=0;i<m;++i)for(unsigned j=0;j<=i;++j){double v0=sv[i*m+j]+noise[i*m+j];sv[i*m+j]=sv[j*m+i]=v0;}
    if(!finite_array(sv,m*m)||!finite_array(ph,n*m)){return OV;}
    vclp_fn_status_t rc=chol(m,sv,l,TOL(m));if(rc==DOM){return VCLP_FN_EST_SINGULAR;}if(rc!=OK){return rc;}TRY(tri(m,0,l,v,sol));for(unsigned i=0;i<m;++i)nis+=sol[i]*sol[i];
    for(unsigned i=0;i<n;++i)TRY(solve(m,l,ph+i*m,g+i*m));
    d.n=n;d.m=m;d.epoch=epoch;TRY(F(store_)(v,m,d.innovation));TRY(F(store_)(sv,m*m,d.covariance));TRY(F(store_)(g,n*m,d.gain));TRY(F(store_)(&nis,1,&d.nis));
    if(gate>0&&nis>(double)gate){*w=d;return VCLP_FN_EST_GATED;}
    double *kh=scratch->kh,*tmp=scratch->tmp,*next=scratch->next,*kr=ph,*term=a,*dx=scratch->y;
    mm(n,m,n,g,a,kh);for(unsigned i=0;i<n;++i)for(unsigned j=0;j<n;++j)kh[i*n+j]=(i==j?1.0:0.0)-kh[i*n+j];
    mm(n,n,n,kh,p,tmp);mmt(n,n,n,tmp,kh,next,1);mm(n,m,m,g,noise,kr);mmt(n,m,n,kr,g,term,1);
    for(unsigned i=0;i<n*n;++i)next[i]+=term[i];
    mm(n,m,1,g,v,dx);for(unsigned i=0;i<n;++i)x[i]+=dx[i];
    TRY(F(store_)(x,n,t.x));TRY(F(commit_cov_)(&t,next));*s=t;*w=d;return OK;
}
static vclp_fn_status_t F(ab_valid_)(const AB *s){if(!s){return BAD;}
    if(s->initialized!=1){return s->initialized?DOM:NI;}
    if(!isfinite(s->position)||!isfinite(s->velocity)||!isfinite(s->alpha)||!isfinite(s->beta)||!isfinite(s->dt)){return NF;}
    if(s->alpha<0||s->alpha>1||s->beta<0||s->beta>2||s->beta>=4-2*(double)s->alpha||(s->alpha==0&&s->beta!=0)||s->dt<0){return DOM;}return OK;}
vclp_fn_status_t API(ab_init)(AB *s,uint64_t epoch,T pos,T vel,T alpha,T beta){if(!s){return BAD;}AB t={0};t.initialized=1;t.epoch=epoch;t.position=pos;t.velocity=vel;t.alpha=alpha;t.beta=beta;TRY(F(ab_valid_)(&t));*s=t;return OK;}
vclp_fn_status_t API(ab_predict)(AB *s,uint64_t epoch,T dt){TRY(F(ab_valid_)(s));
    if(!isfinite(dt)){return NF;}
    if(dt<=0||epoch<=s->epoch){return DOM;}AB t=*s;double v=(double)s->position+(double)dt*s->velocity;TRY(F(store_)(&v,1,&t.position));double elapsed=(double)s->dt+dt;TRY(F(store_)(&elapsed,1,&t.dt));t.epoch=epoch;*s=t;return OK;}
vclp_fn_status_t API(ab_correct)(AB *s,uint64_t epoch,T measurement){TRY(F(ab_valid_)(s));
    if(!isfinite(measurement)){return NF;}
    if(epoch!=s->epoch||s->dt<=0){return DOM;}AB t=*s;double e=(double)measurement-s->position,y=(double)s->position+s->alpha*e,v=(double)s->velocity+(s->beta*e)/s->dt;TRY(F(store_)(&y,1,&t.position));TRY(F(store_)(&v,1,&t.velocity));t.dt=0;*s=t;return OK;}
vclp_fn_status_t API(quat_normalize)(const T *q,T *out){double a[4];
    if(!out){return BAD;}TRY(F(load_)(q,4,a));TRY(norm(a,4));return F(store_)(a,4,out);}
vclp_fn_status_t API(quat_mul)(const T *a,const T *b,T *out){double x[4],y[4],z[4];
    if(!out){return BAD;}TRY(F(load_)(a,4,x));TRY(F(load_)(b,4,y));qmul(x,y,z);return F(store_)(z,4,out);}
vclp_fn_status_t API(quat_rotate)(const T *q,const T *v,uint32_t inverse,T *out){double a[4],x[3],y[3];
    if(!out){return BAD;}
    if(inverse>1){return DOM;}TRY(F(load_)(q,4,a));TRY(F(load_)(v,3,x));TRY(norm(a,4));rotate(a,x,inverse,y);return F(store_)(y,3,out);}
vclp_fn_status_t API(imu_complementary)(const T *q,const T *gyro,const T *accel,T dt,T weight,T *out){
    double a[4],g[3],up[3]={0,0,1},delta[4]={1,0,0,0},b[4],pred[3],err[3],v[3];
    if(!out){return BAD;}
    if(!isfinite(dt)||!isfinite(weight)){return NF;}
    if(dt<=0||weight<0||weight>1){return DOM;}
    TRY(F(load_)(q,4,a));TRY(F(load_)(gyro,3,g));TRY(norm(a,4));
    for(unsigned i=0;i<3;++i)delta[i+1]=0.5*(double)dt*g[i];
    if(!finite_array(delta,4)){return OV;}
    double angle2=0;for(unsigned i=1;i<4;++i)angle2+=delta[i]*delta[i];
    if(!isfinite(angle2)){return OV;}if(angle2>0.25){return DOM;}
    TRY(norm(delta,4));qmul(a,delta,b);TRY(norm(b,4));
    if(accel){TRY(F(load_)(accel,3,v));TRY(norm(v,3));rotate(b,up,1,pred);cross(v,pred,err);delta[0]=1;for(unsigned i=0;i<3;++i)delta[i+1]=0.5*(double)weight*err[i];TRY(norm(delta,4));qmul(b,delta,a);TRY(norm(a,4));}else memcpy(a,b,sizeof(a));
    return F(store_)(a,4,out);
}
#undef CAT0
#undef CAT
#undef F
#undef API
#undef TYPE
#undef STATE
#undef WORK
#undef AB
#undef TOL
#undef PSD_TOL
