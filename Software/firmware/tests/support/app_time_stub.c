#include "app_time.h"
#include "app_time_stub.h"

static uint32_t s_tick_ms = 0u;
static uint32_t s_microseconds = 0u;

uint32_t AppTime_GetTickMs(void)
{
    return s_tick_ms;
}

uint32_t AppTime_GetMicroseconds(void)
{
    return s_microseconds;
}

void AppTime_SleepUntil(uint32_t target_tick_ms)
{
    if (target_tick_ms > s_tick_ms) {
        s_microseconds += (target_tick_ms - s_tick_ms) * 1000u;
        s_tick_ms = target_tick_ms;
    }
}

void AppTimeStub_SetTick(uint32_t ms)
{
    s_tick_ms = ms;
}

void AppTimeStub_SetMicroseconds(uint32_t us)
{
    s_microseconds = us;
}

void AppTimeStub_Advance(uint32_t delta_ms, uint32_t delta_us)
{
    s_tick_ms += delta_ms;
    s_microseconds += delta_ms * 1000u + delta_us;
}

uint32_t AppTimeStub_GetTick(void)
{
    return s_tick_ms;
}