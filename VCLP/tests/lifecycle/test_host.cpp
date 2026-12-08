#include "core/lifecycle/host.hpp"

#include <cassert>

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
    assert(first.validate() == VCLP_OK);
    assert(first.start() == VCLP_INVALID);
    assert(first.init() == VCLP_OK && first.state() == State::ready);
    assert(first.start() == VCLP_OK && first.state() == State::running);
    assert(first.unload() == VCLP_BUSY);
    assert(first.step(999) == VCLP_NOT_FOUND);
    assert(first.step(7) == VCLP_OK);
    assert(second.init() == VCLP_OK);
    assert(second.start() == VCLP_OK);
    broken.fail = true;
    assert(second.step(7) == VCLP_FAULT && second.state() == State::fault);
    assert(first.step(7) == VCLP_OK && first.state() == State::running);
    assert(first.stop() == VCLP_OK && first.state() == State::ready);
    assert(first.step(7) == VCLP_INVALID);
    assert(first.shutdown() == VCLP_OK && first.state() == State::shutdown);
    assert(first.unload() == VCLP_OK && first.state() == State::unloaded);
    assert(first.init() == VCLP_INVALID);
    HostApp invalid(nullptr, &healthy);
    assert(invalid.validate() == VCLP_INCOMPAT);
}
