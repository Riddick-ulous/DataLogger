#ifndef APP_TIME_STUB_H
#define APP_TIME_STUB_H

#include <stdint.h>

void AppTimeStub_SetTick(uint32_t ms);
void AppTimeStub_SetMicroseconds(uint32_t us);
void AppTimeStub_Advance(uint32_t delta_ms, uint32_t delta_us);
uint32_t AppTimeStub_GetTick(void);

#endif /* APP_TIME_STUB_H */