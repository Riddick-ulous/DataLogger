#define CAT0(a,b) a##b
#define CAT(a,b) CAT0(a,b)
#define F(a) CAT(a,S)
#define API(a) F(vclp_fn_##a##_)
#define TYPE(a) CAT(API(a),_t)
#define OK VCLP_FN_OK
#define EQ(a,b) CHECK(fabs((double)(a)-(double)(b))<TOL*(1+fabs((double)(b))))
static void F(matrix_)(void){
    T a[4]={4,2,2,3},l[4],rhs[2]={2,3},v[2],out[4];
    CHECK(API(cov_validate)(2,a)==OK);CHECK(API(cholesky)(2,a,l)==OK);
    EQ(l[0],2);EQ(l[1],0);EQ(l[2],1);EQ(l[3],sqrt(2));
    CHECK(API(tri_solve)(2,0,l,rhs,v)==OK);EQ(v[0],1);EQ(v[1],sqrt(2));
    CHECK(API(tri_solve)(2,1,l,v,v)==OK);EQ(v[0],0);EQ(v[1],1);
    CHECK(API(mat_gram)(2,2,l,out)==OK);for(unsigned i=0;i<4;i++)EQ(out[i],a[i]);
    T rect[6]={1,2,3,4,5,6};CHECK(API(mat_transpose)(2,3,rect,rect)==OK);T expected[6]={1,4,2,5,3,6};for(unsigned i=0;i<6;i++)EQ(rect[i],expected[i]);
    CHECK(API(mat_mul)(2,2,2,a,a,out)==OK);EQ(out[0],20);EQ(out[1],14);EQ(out[2],14);EQ(out[3],13);
    CHECK(API(mat_add)(2,2,a,a,out)==OK);EQ(out[0],8);EQ(out[3],6);
    CHECK(API(vec_dot)(2,rhs,rhs,v)==OK);EQ(v[0],13);CHECK(API(vec_norm)(2,rhs,v)==OK);EQ(v[0],sqrt(13));
    T semidefinite[4]={1,1,1,1};CHECK(API(cov_validate)(2,semidefinite)==OK);CHECK(API(cholesky)(2,semidefinite,l)==VCLP_FN_DOMAIN);
    T mixed[4]={1,0,0,(T)1e-20};CHECK(API(cov_validate)(2,mixed)==OK);CHECK(API(cholesky)(2,mixed,l)==VCLP_FN_DOMAIN);
    T invalid[4]={1,2,2,1};CHECK(API(cov_validate)(2,invalid)==VCLP_FN_DOMAIN);
    T f[4],q[4];CHECK(API(cv_model)((T).5,2,f,q)==OK);EQ(f[1],.5);EQ(q[0],1.0/12);EQ(q[1],.25);EQ(q[3],1);
    T near_indef[4]={1,(T)1.000001,(T)1.000001,1};CHECK(API(cov_validate)(2,near_indef)==VCLP_FN_DOMAIN);
    T zeros[4]={0};CHECK(API(cov_validate)(2,zeros)==OK);
    T asym[4]={1,0,1,1};CHECK(API(cov_validate)(2,asym)==VCLP_FN_DOMAIN);
    T zdiag[4]={0,1,1,1};CHECK(API(cov_validate)(2,zdiag)==VCLP_FN_DOMAIN);
    T negative[4]={-1,0,0,1};CHECK(API(cov_validate)(2,negative)==VCLP_FN_DOMAIN);
}
static void F(errors_)(void){
    TYPE(kf) s={0},before;TYPE(kf_workspace) w={0},wb;vclp_fn_kf_scratch_t sc;
    T x[2]={1,2},p[4]={1,0,0,1},f[4]={1,1,0,1},q[4]={0},h[2]={1,0},r=1,z=3;
    CHECK(API(kf_predict)(&s,1,f,q,NULL,&sc)==VCLP_FN_NOT_INITIALIZED);
    CHECK(API(kf_init)(&s,2,0,x,p)==OK);before=s;wb=w;
    CHECK(API(kf_predict)(&s,0,f,q,NULL,&sc)==VCLP_FN_DOMAIN);CHECK(!memcmp(&s,&before,sizeof(s)));
    f[3]=(T)NAN;CHECK(API(kf_predict)(&s,1,f,q,NULL,&sc)==VCLP_FN_NONFINITE);CHECK(!memcmp(&s,&before,sizeof(s)));f[3]=1;
    f[3]=(T)MAXVAL;CHECK(API(kf_predict)(&s,1,f,q,NULL,&sc)==VCLP_FN_OVERFLOW);CHECK(!memcmp(&s,&before,sizeof(s)));f[3]=1;
    q[0]=-1;CHECK(API(kf_predict)(&s,1,f,q,NULL,&sc)==VCLP_FN_DOMAIN);CHECK(!memcmp(&s,&before,sizeof(s)));q[0]=0;
    CHECK(API(kf_predict)(&s,1,f,q,NULL,&sc)==OK);before=s;
    CHECK(API(kf_correct)(&s,0,1,h,&r,&z,NULL,0,&w,&sc)==VCLP_FN_DOMAIN);
    CHECK(API(kf_correct)(&s,2,1,h,&r,&z,NULL,0,&w,&sc)==VCLP_FN_DOMAIN);
    r=-1;CHECK(API(kf_correct)(&s,1,1,h,&r,&z,NULL,0,&w,&sc)==VCLP_FN_DOMAIN);r=1;
    CHECK(API(kf_correct)(&s,1,0,NULL,NULL,NULL,NULL,0,&w,NULL)==VCLP_FN_EST_MISSING);
    CHECK(!memcmp(&s,&before,sizeof(s))&&!memcmp(&w,&wb,sizeof(w)));
    T zero[2]={0,0};r=0;CHECK(API(kf_correct)(&s,1,1,zero,&r,&z,NULL,0,&w,&sc)==VCLP_FN_EST_SINGULAR);
    CHECK(!memcmp(&s,&before,sizeof(s))&&!memcmp(&w,&wb,sizeof(w)));r=1;
    z=(T)INFINITY;CHECK(API(kf_correct)(&s,1,1,h,&r,&z,NULL,0,&w,&sc)==VCLP_FN_NONFINITE);
    z=(T)MAXVAL;CHECK(API(kf_correct)(&s,1,1,h,&r,&z,NULL,0,&w,&sc)==VCLP_FN_OVERFLOW);
    CHECK(!memcmp(&s,&before,sizeof(s))&&!memcmp(&w,&wb,sizeof(w)));
    z=100;CHECK(API(kf_correct)(&s,1,1,h,&r,&z,NULL,1,&w,&sc)==VCLP_FN_EST_GATED);CHECK(!memcmp(&s,&before,sizeof(s)));CHECK(w.nis>1);wb=w;
    CHECK(API(kf_correct)(&s,1,1,h,&r,&z,NULL,(T)NAN,&w,&sc)==VCLP_FN_NONFINITE);CHECK(!memcmp(&w,&wb,sizeof(w)));
    CHECK(API(kf_predict)(&s,2,f,q,NULL,(vclp_fn_kf_scratch_t *)(void*)&s)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(API(kf_correct)(&s,1,1,h,&r,&z,NULL,0,(TYPE(kf_workspace)*)(void*)&s,&sc)==VCLP_FN_INVALID_ARGUMENT);
    CHECK(!memcmp(&s,&before,sizeof(s)));
    /* Late overflow after finite innovation, gain and NIS; state/output rollback. */
    T max=(T)MAXVAL,xx=(T)(max*(T).9),pp=max,hh=(T).1,rr=0,zz=(T)(max*(T).02),model=0;
    CHECK(API(kf_init)(&s,1,0,&xx,&pp)==OK);before=s;wb=w;
    CHECK(API(kf_correct)(&s,0,1,&hh,&rr,&zz,&model,0,&w,&sc)==VCLP_FN_OVERFLOW);
    CHECK(!memcmp(&s,&before,sizeof(s))&&!memcmp(&w,&wb,sizeof(w)));
    T bad[4]={1,0,0,(T)MAXVAL},out[4]={1,2,3,4},out0[4];memcpy(out0,out,sizeof(out));CHECK(API(mat_mul)(2,2,2,bad,bad,out)==VCLP_FN_OVERFLOW);CHECK(!memcmp(out,out0,sizeof(out)));
    CHECK(API(mat_mul)(9,2,2,bad,bad,out)==VCLP_FN_DOMAIN);
    CHECK(API(cv_model)((T)MAXVAL,(T)MAXVAL,f,q)==VCLP_FN_OVERFLOW);EQ(f[0],1);EQ(f[1],1);EQ(q[0],0);
    CHECK(API(cv_model)(0,1,f,q)==VCLP_FN_DOMAIN);
    CHECK(API(kf_init)(&s,9,0,x,p)==VCLP_FN_DOMAIN);
    T neg=(T)-1;CHECK(API(kf_init)(&s,1,0,&xx,&neg)==VCLP_FN_DOMAIN);CHECK(!memcmp(&s,&before,sizeof(s)));
    CHECK(API(kf_correct)(&s,0,5,&hh,&rr,&zz,&model,0,&w,&sc)==VCLP_FN_DOMAIN);
    CHECK(!memcmp(&s,&before,sizeof(s))&&!memcmp(&w,&wb,sizeof(w)));
    TYPE(kf) other={0};T one=1,zero0=0,two=2;
    CHECK(API(kf_init)(&s,1,0,&one,&one)==OK);CHECK(API(kf_init)(&other,1,0,&two,&one)==OK);
    CHECK(API(kf_predict)(&s,1,&two,&zero0,NULL,&sc)==OK);
    CHECK(API(kf_predict)(&other,1,&two,&zero0,NULL,&sc)==OK);EQ(s.x[0],2);EQ(other.x[0],4);
    CHECK(API(kf_correct)(&s,1,1,&one,&one,&one,NULL,0,&w,&sc)==OK);EQ(other.x[0],4);EQ(s.x[0],1.2);EQ(s.p[0],.8);EQ(w.gain[0],.8);EQ(w.nis,.2);

}
static void F(quat_)(void){
    T q[4]={(T)sqrt(.5),0,0,(T)sqrt(.5)},v[3]={1,0,0},o[3],b[4];
    CHECK(API(quat_rotate)(q,v,0,o)==OK);EQ(o[0],0);EQ(o[1],1);EQ(o[2],0);
    CHECK(API(quat_rotate)(q,o,1,o)==OK);EQ(o[0],1);EQ(o[1],0);
    CHECK(API(quat_mul)(q,q,b)==OK);EQ(b[0],0);EQ(b[3],1);
    T large[4]={(T)MAXVAL,(T)MAXVAL,0,0};CHECK(API(quat_normalize)(large,b)==OK);EQ(b[0],sqrt(.5));EQ(b[1],sqrt(.5));
    T gyro[3]={0,0,0},up[3]={0,0,1},tilt[4]={(T)cos(.2),(T)sin(.2),0,0};
    for(unsigned i=0;i<1000;i++)CHECK(API(imu_complementary)(tilt,gyro,up,(T).01,(T).1,tilt)==OK);
    EQ(tilt[0],1);EQ(tilt[1],0);
    T ident[4]={1,0,0,0};gyro[2]=1;
    for(unsigned i=0;i<100;i++)CHECK(API(imu_complementary)(ident,gyro,NULL,(T).01,0,ident)==OK);
    double angle=200*atan((double)(T).01/2);EQ(ident[0],cos(angle/2));EQ(ident[3],sin(angle/2));
    CHECK(API(vec_norm)(4,ident,b)==OK);EQ(b[0],1);
    T z[4]={0};memcpy(b,q,sizeof(q));CHECK(API(quat_normalize)(z,b)==VCLP_FN_DOMAIN);CHECK(!memcmp(b,q,sizeof(q)));
    gyro[0]=1000;CHECK(API(imu_complementary)(q,gyro,NULL,(T).1,0,b)==VCLP_FN_DOMAIN);CHECK(!memcmp(b,q,sizeof(q)));
}
static void F(long_)(void){
    TYPE(kf) s;TYPE(kf_workspace) w;vclp_fn_kf_scratch_t sc;
    T x[2]={0,1},p[4]={1,0,0,1},f[4]={1,(T).001,0,1},q[4]={(T)1e-7,0,0,(T)1e-5},h[2]={1,0},r=(T).01;
    CHECK(API(kf_init)(&s,2,0,x,p)==OK);
    for(uint64_t i=1;i<=200000;i++){CHECK(API(kf_predict)(&s,i,f,q,NULL,&sc)==OK);if(i%10==0){T z=(T)((double)i*.001);CHECK(API(kf_correct)(&s,i,1,h,&r,&z,NULL,0,&w,&sc)==OK);}CHECK(s.p[1]==s.p[2]);}
    CHECK(fabs((double)s.x[0]-200)<.002);CHECK(fabs((double)s.x[1]-1)<.002);CHECK(API(cov_validate)(2,s.p)==OK);
    TYPE(ab) ab={0};CHECK(API(ab_init)(&ab,0,0,1,(T).5,(T).2)==OK);CHECK(API(ab_predict)(&ab,1,(T).5)==OK);CHECK(API(ab_predict)(&ab,2,(T).5)==OK);CHECK(API(ab_correct)(&ab,2,2)==OK);EQ(ab.position,1.5);EQ(ab.velocity,1.2);CHECK(API(ab_correct)(&ab,2,2)==VCLP_FN_DOMAIN);
}
static void F(read_)(T *a,unsigned n){for(unsigned i=0;i<n;++i){double v;CHECK(scanf("%lf",&v)==1);a[i]=(T)v;}}
static void F(print_)(const T *a,unsigned n){for(unsigned i=0;i<n;++i)printf(" %.17g",(double)a[i]);}
static int F(probe_)(void){
    TYPE(kf) s={0};TYPE(kf_workspace) w={0};vclp_fn_kf_scratch_t sc;
    T a[64],b[64],c[8],d[8];char op[8];unsigned n=0,m=0,mode;uint64_t epoch;int rc;
    while(scanf("%7s",op)==1){
        CHECK(scanf("%" SCNu64,&epoch)==1);
        if(!strcmp(op,"rot")){F(read_)(a,4);F(read_)(b,3);CHECK(scanf("%u",&mode)==1);rc=API(quat_rotate)(a,b,mode,c);printf("%d %" PRIu64,rc,epoch);F(print_)(c,3);puts("");continue;}
        if(!strcmp(op,"mat")){unsigned k,j;CHECK(scanf("%u%u%u",&n,&k,&j)==3);CHECK(n&&k&&j&&n<=8&&k<=8&&j<=8);F(read_)(a,n*k);F(read_)(b,k*j);T result[64];rc=API(mat_mul)(n,k,j,a,b,result);printf("%d %" PRIu64,rc,epoch);F(print_)(result,n*j);puts("");continue;}
        if(!strcmp(op,"chol")){CHECK(scanf("%u",&n)==1);CHECK(n&&n<=8);F(read_)(a,n*n);F(read_)(c,n);T result[64];rc=API(cholesky)(n,a,result);CHECK(rc==OK);rc=API(tri_solve)(n,0,result,c,d);CHECK(rc==OK);rc=API(tri_solve)(n,1,result,d,c);printf("%d %" PRIu64,rc,epoch);F(print_)(result,n*n);F(print_)(c,n);puts("");continue;}
        if(!strcmp(op,"init")){CHECK(scanf("%u",&n)==1);CHECK(n>=1&&n<=8);F(read_)(c,n);F(read_)(a,n*n);rc=API(kf_init)(&s,n,epoch,c,a);}
        else if(!strcmp(op,"pred")){CHECK(scanf("%u",&mode)==1);F(read_)(a,n*n);F(read_)(b,n*n);if(mode)F(read_)(c,n);rc=API(kf_predict)(&s,epoch,a,b,mode?c:NULL,&sc);}
        else if(!strcmp(op,"corr")){double gate;CHECK(scanf("%u%u%lf",&m,&mode,&gate)==3);CHECK(m>=1&&m<=4);F(read_)(a,m*n);F(read_)(b,m*m);F(read_)(c,m);if(mode)F(read_)(d,m);rc=API(kf_correct)(&s,epoch,m,a,b,c,mode?d:NULL,(T)gate,&w,&sc);}
        else if(!strcmp(op,"miss")){rc=API(kf_correct)(&s,epoch,0,NULL,NULL,NULL,NULL,0,NULL,NULL);}
        else return 2;
        printf("%d %" PRIu64,rc,s.epoch);F(print_)(s.x,n);F(print_)(s.p,n*n);
        if(!strcmp(op,"corr")&&(rc==OK||rc==VCLP_FN_EST_GATED)){F(print_)(w.innovation,m);F(print_)(w.covariance,m*m);F(print_)(w.gain,n*m);F(print_)(&w.nis,1);}
        puts("");
    }return 0;
}
#undef CAT0
#undef CAT
#undef F
#undef API
#undef TYPE
#undef OK
#undef EQ
