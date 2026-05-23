#include "stm_core.h"

int stm_core_dispatch(
    stm_core_state_t *state,
    stm_bus_id_t bus_id,
    const uint8_t *request,
    size_t request_len,
    uint8_t *response,
    size_t *response_len
) {
    (void)state;
    (void)bus_id;
    (void)request;
    (void)request_len;
    (void)response;
    if (response_len) {
        *response_len = 0u;
    }
    /* Phase-1 stub:
       - real frame parsing/encoding follows in the next step
       - dispatcher entry point already exists for native and STM32 builds */
    return (int)STM_STATUS_ERROR;
}
