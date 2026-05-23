#ifndef STM_CORE_PLATFORM_H
#define STM_CORE_PLATFORM_H

#include <stdint.h>
#include <stddef.h>

typedef struct {
    int (*platform_can_send)(uint32_t arbitration_id, const uint8_t *data, size_t len, int is_extended);
    int (*platform_can_receive)(uint32_t *arbitration_id, uint8_t *data, size_t *len, int *is_extended);
    int (*platform_gpio_read)(uint32_t gpio_id);
    void (*platform_gpio_write)(uint32_t gpio_id, int value);
    uint16_t (*platform_adc_read)(uint32_t channel_id);
    uint32_t (*platform_get_tick_ms)(void);
    void (*platform_reset_request)(void);
} stm_core_platform_api_t;

#endif
