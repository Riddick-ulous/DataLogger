#include "app_main.h"

#include "app_loop.h"
#include "app_tasks.h"

void App_Init(void)
{
    AppLoop_Init();
    AppTasks_Init();
}

void App_RunOnce(void)
{
    AppLoop_Poll();
}

void App_NotifyTick(void)
{
    AppLoop_Poll();
}
