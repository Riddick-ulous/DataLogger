#include "app_tasks.h"

#include "app_loop.h"
#include "app_datalogger.h"
#include "app_transport.h"

static void AppTasks_On1ms(void)
{
    AppTransport_Service();
    DataLogger_On1ms();
}

static void AppTasks_On10ms(void)
{
    DataLogger_On10ms();
}

static void AppTasks_On100ms(void)
{
    DataLogger_On100ms();
}

void AppTasks_Init(void)
{
    AppTransport_Init();
    DataLogger_Init();
    AppLoop_Register(APP_LOOP_1MS, AppTasks_On1ms);
    AppLoop_Register(APP_LOOP_10MS, AppTasks_On10ms);
    AppLoop_Register(APP_LOOP_100MS, AppTasks_On100ms);
}
