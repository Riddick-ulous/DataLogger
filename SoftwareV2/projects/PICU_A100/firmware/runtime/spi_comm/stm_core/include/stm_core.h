#ifndef STM_CORE_H
#define STM_CORE_H

#include <stdint.h>
#include <stddef.h>

#include "stm_core_platform.h"

#ifdef __cplusplus
extern "C" {
#endif

#define STM_CORE_PROTOCOL_VERSION 1u
#define STM_CORE_MAX_PAYLOAD 512u

typedef enum {
    STM_BUS_CONTROL = 0,
    STM_BUS_DATA = 1,
    STM_BUS_SERVICE = 2
} stm_bus_id_t;

typedef enum {
    STM_STATUS_OK = 0,
    STM_STATUS_ERROR = 1,
    STM_STATUS_BUSY = 2,
    STM_STATUS_WRONG_BUS = 3,
    STM_STATUS_CRC_ERROR = 4,
    STM_STATUS_INVALID_LENGTH = 5,
    STM_STATUS_UNKNOWN_COMMAND = 6
} stm_response_status_t;

typedef struct {
    uint32_t arbitration_id;
    uint8_t data[8];
    uint8_t dlc;
    uint8_t is_extended;
} stm_can_frame_t;

typedef struct {
    uint8_t irq_to_rpi;
    uint8_t rpi_ready_to_stm;
    uint8_t boot_or_service_req;
    uint8_t reset_asserted;
} stm_gpio_state_t;

typedef struct {
    uint16_t channel_id;
    uint16_t value;
} stm_adc_sample_t;

typedef struct {
    uint16_t can_rx_pending;
    uint16_t can_tx_pending;
    uint16_t dropped_rx_frames;
    uint16_t dropped_tx_frames;
} stm_queue_status_t;

typedef struct {
    uint8_t app_running;
    uint8_t bootloader_mode;
    uint8_t logging_active;
    uint32_t error_flags;
    stm_gpio_state_t gpio;
    stm_queue_status_t queue_status;
} stm_core_state_t;

void stm_core_init(stm_core_state_t *state, const stm_core_platform_api_t *platform);
void stm_core_reset(stm_core_state_t *state);
uint32_t stm_core_crc32(const uint8_t *data, size_t len);
int stm_core_dispatch(
    stm_core_state_t *state,
    stm_bus_id_t bus_id,
    const uint8_t *request,
    size_t request_len,
    uint8_t *response,
    size_t *response_len
);

#ifdef __cplusplus
}
#endif

#endif
