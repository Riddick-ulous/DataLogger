#include "vclp_abi.h"

struct vclp_ctx {
    int state;
    unsigned samples;
};

static vclp_status_t init(vclp_ctx_t* context) {
    if (!context || context->state != 0) return VCLP_INVALID;
    context->state = 1;
    return VCLP_OK;
}

static vclp_status_t start(vclp_ctx_t* context) {
    if (!context || context->state != 1) return VCLP_INVALID;
    context->state = 2;
    return VCLP_OK;
}

static vclp_status_t step(vclp_ctx_t* context) {
    if (!context || context->state != 2) return VCLP_INVALID;
    ++context->samples;
    return VCLP_OK;
}

static vclp_status_t stop(vclp_ctx_t* context) {
    if (!context || context->state != 2) return VCLP_INVALID;
    context->state = 1;
    return VCLP_OK;
}

static vclp_status_t shutdown(vclp_ctx_t* context) {
    if (!context || context->state != 1) return VCLP_INVALID;
    context->state = 3;
    return VCLP_OK;
}

static const vclp_task_entry_t tasks[] = {{1, step}};
static const vclp_app_desc_v1_t app = {
    sizeof(vclp_app_desc_v1_t), 1, 0,
    {0xd7, 0xdc, 0xdb, 0x6a, 0xb0, 0xa2, 0x4c, 0x48, 0x9b, 0xf0, 0x93, 0x0d, 0xb5, 0x08, 0x10, 0x42},
    1, tasks, init, start, stop, shutdown
};

const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &app; }

size_t vclp_c_layout(unsigned field) {
    const size_t layout[] = {
        sizeof(vclp_value_t), _Alignof(vclp_value_t), offsetof(vclp_value_t, generation),
        sizeof(vclp_app_desc_v1_t), offsetof(vclp_app_desc_v1_t, tasks),
        sizeof(vclp_api_v1_t), offsetof(vclp_api_v1_t, publish), sizeof(vclp_task_entry_t)
    };
    return layout[field];
}

int vclp_run_reference_app(const vclp_app_desc_v1_t* descriptor) {
    vclp_ctx_t context = {0, 0};
    return descriptor->init(&context) == VCLP_OK &&
           descriptor->start(&context) == VCLP_OK &&
           descriptor->task_count == 1 &&
           descriptor->tasks[0].step(&context) == VCLP_OK &&
           descriptor->stop(&context) == VCLP_OK &&
           descriptor->tasks[0].step(&context) == VCLP_INVALID &&
           descriptor->shutdown(&context) == VCLP_OK &&
           context.state == 3 && context.samples == 1;
}
