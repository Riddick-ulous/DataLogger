#include "app_loop.h"
#include "app_time.h"

#include <stdint.h>
#include <stddef.h>
#include <string.h>

typedef struct {
    uint32_t period_ms;
    uint32_t last_tick_ms;
    app_loop_callback_t callback;
    app_loop_metrics_t metrics;
} app_loop_slot_t;

static app_loop_slot_t s_loops[APP_LOOP_COUNT];

static void AppLoop_UpdateMetrics(app_loop_slot_t *slot, uint32_t exec_time_us)
{
    slot->metrics.last_exec_time_us = exec_time_us;
    uint32_t denom_us = slot->period_ms * 1000u;
    uint32_t usage = denom_us ? (exec_time_us * 1000u) / denom_us : 0u;
    if (usage > UINT16_MAX) {
        usage = UINT16_MAX;
    }
    slot->metrics.usage_permille = (uint16_t)usage;
    if (usage > slot->metrics.max_usage_permille) {
        slot->metrics.max_usage_permille = (uint16_t)usage;
    }
}

void AppLoop_Init(void)
{
    const uint32_t default_periods[APP_LOOP_COUNT] = {1u, 10u, 100u};
    memset(s_loops, 0, sizeof(s_loops));
    uint32_t now_ms = AppTime_GetTickMs();
    for (size_t i = 0u; i < APP_LOOP_COUNT; ++i) {
        s_loops[i].period_ms = default_periods[i];
        s_loops[i].last_tick_ms = now_ms;
    }
}

void AppLoop_Register(app_loop_id_t loop, app_loop_callback_t callback)
{
    if (loop >= APP_LOOP_COUNT) {
        return;
    }
    s_loops[loop].callback = callback;
}

static void AppLoop_ExecuteSlot(app_loop_slot_t *slot)
{
    uint32_t start_us = AppTime_GetMicroseconds();
    slot->metrics.last_start_us = start_us;
    if (slot->callback) {
        slot->callback();
    }
    uint32_t end_us = AppTime_GetMicroseconds();
    uint32_t exec_time = (end_us >= start_us) ? (end_us - start_us) : (UINT32_MAX - start_us + end_us + 1u);
    AppLoop_UpdateMetrics(slot, exec_time);
}

void AppLoop_Poll(void)
{
    uint32_t now_ms = AppTime_GetTickMs();
    for (size_t i = 0u; i < APP_LOOP_COUNT; ++i) {
        app_loop_slot_t *slot = &s_loops[i];
        if ((uint32_t)(now_ms - slot->last_tick_ms) >= slot->period_ms) {
            slot->last_tick_ms = now_ms;
            AppLoop_ExecuteSlot(slot);
        }
    }
}

void AppLoop_ForceExecute(app_loop_id_t loop)
{
    if (loop >= APP_LOOP_COUNT) {
        return;
    }
    AppLoop_ExecuteSlot(&s_loops[loop]);
}

app_loop_metrics_t AppLoop_GetMetrics(app_loop_id_t loop)
{
    app_loop_metrics_t empty = {0};
    if (loop >= APP_LOOP_COUNT) {
        return empty;
    }
    return s_loops[loop].metrics;
}

void AppLoop_ResetMaxUsage(app_loop_id_t loop)
{
    if (loop >= APP_LOOP_COUNT) {
        return;
    }
    s_loops[loop].metrics.max_usage_permille = 0u;
}
