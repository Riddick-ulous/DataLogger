#ifndef APP_TIME_H
#define APP_TIME_H

#include <stdint.h>

uint32_t AppTime_GetTickMs(void);
uint32_t AppTime_GetMicroseconds(void);
void AppTime_SleepUntil(uint32_t target_tick_ms);

#endif /* APP_TIME_H */
