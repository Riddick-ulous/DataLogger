#include "core/lifecycle/host.hpp"
#include "core/scheduler/host.hpp"

#include <cassert>

struct vclp_ctx { unsigned state = 0; unsigned values = 0; };

static vclp_status_t init(vclp_ctx_t* ctx) {
    if (ctx->state != 0) return VCLP_INVALID;
    ctx->state = 1;
    return VCLP_OK;
}
static vclp_status_t start(vclp_ctx_t* ctx) {
    if (ctx->state != 1) return VCLP_INVALID;
    ctx->state = 2;
    return VCLP_OK;
}
static vclp_status_t step(vclp_ctx_t* ctx) {
    if (ctx->state != 2) return VCLP_INVALID;
    ++ctx->values;
    return VCLP_OK;
}
static vclp_status_t stop(vclp_ctx_t* ctx) {
    if (ctx->state != 2) return VCLP_INVALID;
    ctx->state = 1;
    return VCLP_OK;
}
static vclp_status_t shutdown(vclp_ctx_t* ctx) {
    if (ctx->state != 1) return VCLP_INVALID;
    ctx->state = 3;
    return VCLP_OK;
}

static const vclp_task_entry_t tasks[] = {{9, step}};
static const vclp_app_desc_v1_t descriptor = {
    sizeof(vclp_app_desc_v1_t), 1, 0, {}, 1, tasks, init, start, stop, shutdown
};

int main() {
    vclp_ctx_t ctx;
    vclp::lifecycle::HostApp app(&descriptor, &ctx);
    assert(app.init() == VCLP_OK);
    assert(app.start() == VCLP_OK);
    vclp::scheduler::HostScheduler scheduler(100);
    scheduler.add({9, 2, 10, 500, 100, 400, 50, tasks[0].step, &ctx});
    const auto& releases = scheduler.run_until(1200);
    assert(releases.size() == 3);
    assert(releases[0].scheduled_ns == 200 && releases[1].scheduled_ns == 700 &&
           releases[2].scheduled_ns == 1200);
    for (const auto& release : releases) {
        assert(release.core == 2 && release.status == VCLP_OK &&
               !release.deadline_missed && !release.skipped);
    }
    assert(ctx.values == 3);
    assert(app.stop() == VCLP_OK);
    assert(app.shutdown() == VCLP_OK);
    assert(app.unload() == VCLP_OK);
    assert(ctx.state == 3);
}
