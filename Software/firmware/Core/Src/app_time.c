#include "app_time.h"
#include "stm32g4xx_hal.h"

static uint8_t dwt_ready = 0u;

static void AppTime_InitDwt(void)
{
    if (dwt_ready) {
        return;
    }
#if defined (DWT) && defined (CoreDebug)
    if ((CoreDebug->DEMCR & CoreDebug_DEMCR_TRCENA_Msk) == 0u) {
        CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    }
    DWT->CYCCNT = 0u;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
    dwt_ready = 1u;
#endif
}

uint32_t AppTime_GetTickMs(void)
{
    return HAL_GetTick();
}

uint32_t AppTime_GetMicroseconds(void)
{
    AppTime_InitDwt();
#if defined (DWT)
    if ((DWT->CTRL & DWT_CTRL_CYCCNTENA_Msk) != 0u) {
        uint32_t cycles = DWT->CYCCNT;
        uint32_t hclk = HAL_RCC_GetHCLKFreq();
        if (hclk > 0u) {
            return (uint32_t)((uint64_t)cycles * 1000000ull / (uint64_t)hclk);
        }
    }
#endif
    return HAL_GetTick() * 1000u;
}

void AppTime_SleepUntil(uint32_t target_tick_ms)
{
    while ((int32_t)(target_tick_ms - HAL_GetTick()) > 0) {
        __WFI();
    }
}
