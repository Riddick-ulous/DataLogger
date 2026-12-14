#include "vclp/functions/functions.h"
int main(){vclp_fn_kf_f32_t s{};vclp_fn_kf_scratch_t sc{};vclp_fn_kf_workspace_f32_t w{};float x=0,p=1,f=1,q=.1f,h=1,r=.2f,z=1;
return vclp_fn_kf_init_f32(&s,1,0,&x,&p)||vclp_fn_kf_predict_f32(&s,1,&f,&q,nullptr,&sc)||vclp_fn_kf_correct_f32(&s,1,1,&h,&r,&z,nullptr,0,&w,&sc)||s.x[0]<=0;}
