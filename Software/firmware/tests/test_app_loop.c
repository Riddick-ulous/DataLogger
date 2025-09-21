#include "app_loop.h"
#include "app_metadata.h"
#include "support/app_time_stub.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

static uint32_t g_call_count_1ms = 0u;
static uint32_t g_call_count_10ms = 0u;

static void TestCallback1ms(void)
{
    ++g_call_count_1ms;
    AppTimeStub_Advance(0u, 50u);
}

static void TestCallback10ms(void)
{
    ++g_call_count_10ms;
}

int main(void)
{
    AppTimeStub_SetTick(0u);
    AppTimeStub_SetMicroseconds(0u);

    AppLoop_Init();
    AppLoop_Register(APP_LOOP_1MS, TestCallback1ms);
    AppLoop_Register(APP_LOOP_10MS, TestCallback10ms);

    for (uint32_t ms = 1u; ms <= 20u; ++ms) {
        AppTimeStub_SetTick(ms);
        AppLoop_Poll();
    }

    assert(g_call_count_1ms == 20u);
    assert(g_call_count_10ms == 2u);

    app_loop_metrics_t metrics = AppLoop_GetMetrics(APP_LOOP_1MS);
    assert(metrics.usage_permille <= 1000u);

    size_t variable_count = 0u;
    const app_variable_descriptor_t *vars = AppMetadata_GetVariables(&variable_count);
    assert(variable_count >= 4u);
    assert(vars != NULL);

    const app_variable_descriptor_t *first = &vars[0];
    assert(first->path != NULL && strlen(first->path) > 0u);
    assert(first->description != NULL && strlen(first->description) > 0u);

    uint32_t crc = AppMetadata_GetProjectCrc32();
    assert(crc != 0u);

    const char *version = AppMetadata_GetVersionString();
    assert(version != NULL && strlen(version) > 0u);

    app_metadata_info_t info = {0};
    AppMetadata_GetInfo(&info);
    assert(info.device_id != NULL && strcmp(info.device_id, "stm32g483") == 0);
    assert(info.variable_count == variable_count);
    assert(info.project_crc == crc);

    printf("All firmware host tests passed.\n");
    return 0;
}
