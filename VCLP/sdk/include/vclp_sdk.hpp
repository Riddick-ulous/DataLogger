#ifndef VCLP_SDK_HPP
#define VCLP_SDK_HPP

#include "vclp_abi.h"

namespace vclp {
template <auto Hook>
vclp_status_t guarded_hook(vclp_ctx_t* context) noexcept {
    try {
        return Hook(context);
    } catch (...) {
        return VCLP_FAULT;
    }
}

inline vclp_status_t check_descriptor(const vclp_app_desc_v1_t* descriptor) noexcept {
    constexpr auto header_size = offsetof(vclp_app_desc_v1_t, app_uuid);
    constexpr auto required_size = offsetof(vclp_app_desc_v1_t, shutdown) + sizeof(vclp_hook_t);
    if (!descriptor || descriptor->size < header_size ||
        descriptor->abi_major != 1 || descriptor->size < required_size) {
        return VCLP_INCOMPAT;
    }
    if (!descriptor->init || !descriptor->start || !descriptor->stop || !descriptor->shutdown ||
        (descriptor->task_count && !descriptor->tasks)) {
        return VCLP_INVALID;
    }
    return VCLP_OK;
}
}
#endif
