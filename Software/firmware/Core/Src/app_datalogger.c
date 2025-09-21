#include "app_datalogger.h"
#include "app_metadata.h"
#include "app_transport.h"
#include "app_time.h"

#include <string.h>

static datalogger_status_t s_status = {0};
static uint32_t s_last_frame_us = 0u;
static uint32_t s_frame_period_us = 1000u;

void DataLogger_Init(void)
{
    memset(&s_status, 0, sizeof(s_status));
    s_last_frame_us = AppTime_GetMicroseconds();
}

void DataLogger_On1ms(void)
{
    app_transport_status_t transport = AppTransport_GetStatus();
    if (transport.state == APP_TRANSPORT_STATE_STREAMING) {
        uint32_t now_us = AppTime_GetMicroseconds();
        if ((uint32_t)(now_us - s_last_frame_us) >= s_frame_period_us) {
            s_last_frame_us = now_us;
            s_status.frames_written += 1u;
        }
    }
}

void DataLogger_On10ms(void)
{
    /* Placeholder for housekeeping tasks (buffer rotation, flush etc.). */
}

void DataLogger_On100ms(void)
{
    AppTransport_UpdateFrameStats(s_status.frames_written, s_status.dropped_frames);
    AppTransport_PublishStatus();
}

datalogger_status_t DataLogger_GetStatus(void)
{
    return s_status;
}