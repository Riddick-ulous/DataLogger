#ifndef APP_DATALOGGER_H
#define APP_DATALOGGER_H

#include <stdint.h>

typedef struct {
    uint32_t frames_written;
    uint32_t dropped_frames;
    uint32_t last_error_code;
} datalogger_status_t;

void DataLogger_Init(void);
void DataLogger_On1ms(void);
void DataLogger_On10ms(void);
void DataLogger_On100ms(void);
datalogger_status_t DataLogger_GetStatus(void);

#endif /* APP_DATALOGGER_H */
