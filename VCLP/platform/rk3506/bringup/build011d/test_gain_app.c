/* ABI-call fixture for the actual C application; not a substitute runtime. */
#include "vclp_abi.h"
#include "gain_tokens.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

struct vclp_ctx { vclp_value_t in, out; double gain; unsigned published; vclp_status_t read_status, param_status, publish_status; };
static vclp_status_t read_value(vclp_ctx_t* ctx, vclp_handle_t handle, vclp_value_t* value) {
    assert(handle == GAIN_INPUT);
    *value = ctx->in;
    return ctx->read_status;
}
static vclp_status_t param_read(vclp_ctx_t* ctx, vclp_handle_t handle, void* value, uint32_t size) {
    assert(handle == GAIN_PARAMETER && size == 8);
    memcpy(value, &ctx->gain, size);
    return ctx->param_status;
}
static vclp_status_t publish(vclp_ctx_t* ctx, vclp_handle_t handle, const vclp_value_t* value) {
    assert(handle == GAIN_OUTPUT);
    if (ctx->publish_status == VCLP_OK) { ctx->out = *value; ++ctx->published; }
    return ctx->publish_status;
}
static vclp_api_v1_t api = {.size=sizeof(api), .abi_major=1, .abi_minor=2, .read=read_value,
                            .publish=publish, .param_read=param_read};
const vclp_api_v1_t* vclp_get_api_v1(vclp_ctx_t* ctx) { return ctx ? &api : NULL; }
int main(void) {
    const vclp_app_desc_v1_t* app=vclp_get_app_v1();
    struct vclp_ctx ctx={.in={.type=10,.quality=1,.generation=GAIN_GENERATION,.source_seq=7,.source_ns=10,.epoch=2},.gain=2.0};
    double input=11.0, out;
    memcpy(&ctx.in.bits,&input,8);
    assert(app->abi_major==1 && app->abi_minor==2 && app->task_count==1 && app->tasks[0].task_id==GAIN_TASK);
    assert(app->init(&ctx)==VCLP_OK && app->start(&ctx)==VCLP_OK);
    vclp_hook_t step=app->tasks[0].step;
    assert(step(&ctx)==VCLP_OK && ctx.published==1); memcpy(&out,&ctx.out.bits,8);
    assert(out==22.0 && ctx.out.source_seq==7 && ctx.out.epoch==2 && ctx.out.source_ns==10);
    ctx.gain=3.0; assert(step(&ctx)==VCLP_OK && ctx.published==2); memcpy(&out,&ctx.out.bits,8); assert(out==33.0);
    ctx.read_status=VCLP_STALE; assert(step(&ctx)==VCLP_OK && ctx.published==2);
    ctx.read_status=VCLP_FAULT; assert(step(&ctx)==VCLP_FAULT && ctx.published==2);
    ctx.read_status=VCLP_OK; ctx.param_status=VCLP_STALE; assert(step(&ctx)==VCLP_STALE && ctx.published==2);
    ctx.param_status=VCLP_OK; ctx.gain=INFINITY; assert(step(&ctx)==VCLP_INVALID && ctx.published==2);
    ctx.gain=2; ctx.in.generation++; assert(step(&ctx)==VCLP_INVALID); ctx.in.generation--;
    ctx.in.type=5; assert(step(&ctx)==VCLP_INVALID); ctx.in.type=10;
    ctx.in.quality=3; assert(step(&ctx)==VCLP_INVALID); ctx.in.quality=1;
    ctx.publish_status=VCLP_NO_RESOURCE; assert(step(&ctx)==VCLP_NO_RESOURCE && ctx.published==2);
    api.abi_minor=1; assert(step(&ctx)==VCLP_INCOMPAT); api.abi_minor=2;
    api.size=8; assert(step(&ctx)==VCLP_INCOMPAT); api.size=sizeof(api);
    assert(app->stop(&ctx)==VCLP_OK && app->shutdown(&ctx)==VCLP_OK);
    puts("011D-01 gain application ABI fixture PASS (normal/calibration/metadata/stale/error/type/generation/quality/capacity/version)");
    return 0;
}
