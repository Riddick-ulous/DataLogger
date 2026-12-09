#include "core/lifecycle/host.hpp"

#include <cstdlib>

static void check(bool result) { if (!result) std::abort(); }

struct vclp_ctx { unsigned calls = 0; bool fail = false; };

static vclp_status_t hook(vclp_ctx_t* context) {
    ++context->calls;
    return context->fail ? VCLP_FAULT : VCLP_OK;
}

static const vclp_task_entry_t tasks[] = {{7, hook}};
static const vclp_app_desc_v1_t descriptor = {
    sizeof(vclp_app_desc_v1_t), 1, 0, {}, 1, tasks, hook, hook, hook, hook
};

int main() {
    using namespace vclp::lifecycle;
    vclp_ctx_t healthy, broken;
    HostApp first(&descriptor, &healthy), second(&descriptor, &broken);
    check(first.validate() == VCLP_OK);
    check(first.start() == VCLP_INVALID);
    check(first.init() == VCLP_OK && first.state() == State::ready);
    check(first.start() == VCLP_OK && first.state() == State::running);
    check(first.unload() == VCLP_BUSY);
    check(first.step(999) == VCLP_NOT_FOUND);
    check(first.step(7) == VCLP_OK);
    check(second.init() == VCLP_OK);
    check(second.start() == VCLP_OK);
    broken.fail = true;
    check(second.step(7) == VCLP_FAULT && second.state() == State::fault);
    check(first.step(7) == VCLP_OK && first.state() == State::running);
    check(first.stop() == VCLP_OK && first.state() == State::ready);
    check(first.step(7) == VCLP_INVALID);
    check(first.shutdown() == VCLP_OK && first.state() == State::shutdown);
    check(first.unload() == VCLP_OK && first.state() == State::unloaded);
    check(first.init() == VCLP_INVALID);
    HostApp invalid(nullptr, &healthy);
    check(invalid.validate() == VCLP_INCOMPAT);
}
