#ifndef VCLP_ABI_H
#define VCLP_ABI_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#define VCLP_ALIGN8 alignas(8)
#elif defined(_MSC_VER)
#define VCLP_ALIGN8 __declspec(align(8))
#else
#define VCLP_ALIGN8 _Alignas(8)
#endif

typedef int32_t vclp_status_t;
typedef uint32_t vclp_handle_t;
typedef struct vclp_ctx vclp_ctx_t;

enum {
    VCLP_OK = 0, VCLP_INVALID = -1, VCLP_NOT_FOUND = -2, VCLP_STALE = -3,
    VCLP_BUSY = -4, VCLP_NO_RESOURCE = -5, VCLP_INCOMPAT = -6,
    VCLP_DENIED = -7, VCLP_TIMEOUT = -8, VCLP_FAULT = -9, VCLP_UNSUPPORTED = -10
};

typedef struct {
    VCLP_ALIGN8 uint64_t bits;
    uint64_t source_ns;
    uint32_t source_seq;
    uint32_t epoch;
    uint8_t quality;
    uint8_t type;
    uint16_t reserved;
    uint32_t generation;
} vclp_value_t;

typedef struct {
    uint32_t size;
    uint16_t abi_major;
    uint16_t abi_minor;
    vclp_status_t (*read)(vclp_ctx_t*, vclp_handle_t, vclp_value_t*);
    vclp_status_t (*publish)(vclp_ctx_t*, vclp_handle_t, const vclp_value_t*);
    vclp_status_t (*param_read)(vclp_ctx_t*, vclp_handle_t, void*, uint32_t);
    uint64_t (*now_ns)(vclp_ctx_t*);
    vclp_status_t (*can_send)(vclp_ctx_t*, const void*, uint32_t);
    vclp_status_t (*emit_event)(vclp_ctx_t*, uint32_t, const void*, uint32_t);
    vclp_status_t (*param_lookup)(vclp_ctx_t*, vclp_handle_t, double, double, uint32_t, double*);
    vclp_status_t (*param_part)(vclp_ctx_t*, vclp_handle_t, uint32_t, uint32_t, uint32_t, void*, uint32_t);
    vclp_status_t (*param_trace)(vclp_ctx_t*, vclp_handle_t, const void*, uint32_t);
} vclp_api_v1_t;

typedef vclp_status_t (*vclp_hook_t)(vclp_ctx_t*);
typedef struct {
    uint32_t task_id;
    vclp_hook_t step;
} vclp_task_entry_t;

typedef struct {
    uint32_t size;
    uint16_t abi_major;
    uint16_t abi_minor;
    uint8_t app_uuid[16];
    uint32_t task_count;
    const vclp_task_entry_t* tasks;
    vclp_hook_t init;
    vclp_hook_t start;
    vclp_hook_t stop;
    vclp_hook_t shutdown;
} vclp_app_desc_v1_t;

/* SDK 1.2. Borrowed for the active hook on the invoking thread only. */
const vclp_api_v1_t* vclp_get_api_v1(vclp_ctx_t* ctx);
const vclp_app_desc_v1_t* vclp_get_app_v1(void);

#undef VCLP_ALIGN8
#ifdef __cplusplus
}
#endif
#endif
