#ifndef APP_LOOP_H
#define APP_LOOP_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    APP_LOOP_1MS = 0,
    APP_LOOP_10MS,
    APP_LOOP_100MS,
    APP_LOOP_COUNT
} app_loop_id_t;

typedef void (*app_loop_callback_t)(void);

typedef struct {
    uint16_t usage_permille;
    uint16_t max_usage_permille;
    uint32_t last_start_us;
    uint32_t last_exec_time_us;
} app_loop_metrics_t;

void AppLoop_Init(void);
void AppLoop_Register(app_loop_id_t loop, app_loop_callback_t callback);
void AppLoop_Poll(void);
void AppLoop_ForceExecute(app_loop_id_t loop);
app_loop_metrics_t AppLoop_GetMetrics(app_loop_id_t loop);
void AppLoop_ResetMaxUsage(app_loop_id_t loop);

#ifdef __cplusplus
}
#endif

#endif /* APP_LOOP_H */
