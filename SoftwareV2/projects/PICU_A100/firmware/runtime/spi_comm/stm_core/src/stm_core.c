#include "stm_core.h"

static const stm_core_platform_api_t *g_platform = 0;

void stm_core_init(stm_core_state_t *state, const stm_core_platform_api_t *platform) {
    g_platform = platform;
    stm_core_reset(state);
}

void stm_core_reset(stm_core_state_t *state) {
    if (!state) {
        return;
    }
    state->app_running = 1u;
    state->bootloader_mode = 0u;
    state->logging_active = 0u;
    state->error_flags = 0u;
    state->gpio.irq_to_rpi = 0u;
    state->gpio.rpi_ready_to_stm = 0u;
    state->gpio.boot_or_service_req = 0u;
    state->gpio.reset_asserted = 0u;
    state->queue_status.can_rx_pending = 0u;
    state->queue_status.can_tx_pending = 0u;
    state->queue_status.dropped_rx_frames = 0u;
    state->queue_status.dropped_tx_frames = 0u;
}
