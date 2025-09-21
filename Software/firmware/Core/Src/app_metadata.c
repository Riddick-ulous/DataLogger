#include "app_metadata.h"

#include <string.h>

#define APP_METADATA_DEVICE_ID   "stm32g483"
#define APP_METADATA_DEVICE_ROLE "stm"

static const app_variable_descriptor_t s_variables[] = {
    {
        .id = 0x0001u,
        .name = "stm.systime_ms",
        .type = APP_VAR_TYPE_UINT32,
        .storage_bytes = 4u,
        .gain = 1.0f,
        .offset = 0.0f,
        .rate_hz = 100u,
        .flags = APP_METADATA_FLAG_LOGGABLE | APP_METADATA_FLAG_DIAGNOSTIC,
        .unit = "ms",
        .path = "stm.time.systime",
        .description = "System tick counter in milliseconds",
        .default_value = 0.0f,
        .minimum_value = 0.0f,
        .maximum_value = 4.2949673e9f
    },
    {
        .id = 0x0002u,
        .name = "stm.loop_usage_1ms",
        .type = APP_VAR_TYPE_UINT16,
        .storage_bytes = 2u,
        .gain = 0.1f,
        .offset = 0.0f,
        .rate_hz = 10u,
        .flags = APP_METADATA_FLAG_LOGGABLE | APP_METADATA_FLAG_DIAGNOSTIC,
        .unit = "percent",
        .path = "stm.tasks.loop_1ms.usage",
        .description = "Scheduler load for 1 ms loop",
        .default_value = 0.0f,
        .minimum_value = 0.0f,
        .maximum_value = 100.0f
    },
    {
        .id = 0x0003u,
        .name = "stm.loop_usage_10ms",
        .type = APP_VAR_TYPE_UINT16,
        .storage_bytes = 2u,
        .gain = 0.1f,
        .offset = 0.0f,
        .rate_hz = 10u,
        .flags = APP_METADATA_FLAG_LOGGABLE | APP_METADATA_FLAG_DIAGNOSTIC,
        .unit = "percent",
        .path = "stm.tasks.loop_10ms.usage",
        .description = "Scheduler load for 10 ms loop",
        .default_value = 0.0f,
        .minimum_value = 0.0f,
        .maximum_value = 100.0f
    },
    {
        .id = 0x0100u,
        .name = "stm.parameter.demo",
        .type = APP_VAR_TYPE_UINT16,
        .storage_bytes = 2u,
        .gain = 1.0f,
        .offset = 0.0f,
        .rate_hz = 10u,
        .flags = APP_METADATA_FLAG_LOGGABLE | APP_METADATA_FLAG_WRITABLE,
        .unit = "raw",
        .path = "stm.parameters.demo",
        .description = "Demonstration writable parameter",
        .default_value = 0.0f,
        .minimum_value = 0.0f,
        .maximum_value = 65535.0f
    }
};

static const char *s_version = "0.2.0";

static uint32_t AppMetadata_Crc32Update(uint32_t crc, const void *data, size_t length)
{
    const uint8_t *bytes = (const uint8_t *)data;
    for (size_t i = 0; i < length; ++i) {
        crc ^= bytes[i];
        for (uint8_t bit = 0; bit < 8u; ++bit) {
            uint32_t mask = -(crc & 1u);
            crc = (crc >> 1u) ^ (0xEDB88320u & mask);
        }
    }
    return crc;
}

static void AppMetadata_CrcUpdateString(uint32_t *crc, const char *value)
{
    if (value != NULL) {
        *crc = AppMetadata_Crc32Update(*crc, value, strlen(value));
    }
}

static void AppMetadata_CrcUpdateFloat(uint32_t *crc, float value)
{
    *crc = AppMetadata_Crc32Update(*crc, &value, sizeof(value));
}

const app_variable_descriptor_t *AppMetadata_GetVariables(size_t *count)
{
    if (count != NULL) {
        *count = sizeof(s_variables) / sizeof(s_variables[0]);
    }
    return s_variables;
}

uint32_t AppMetadata_GetProjectCrc32(void)
{
    uint32_t crc = 0xFFFFFFFFu;
    size_t count = 0u;
    const app_variable_descriptor_t *vars = AppMetadata_GetVariables(&count);
    for (size_t i = 0; i < count; ++i) {
        const app_variable_descriptor_t *desc = &vars[i];
        crc = AppMetadata_Crc32Update(crc, &desc->id, sizeof(desc->id));
        crc = AppMetadata_Crc32Update(crc, &desc->type, sizeof(desc->type));
        crc = AppMetadata_Crc32Update(crc, &desc->storage_bytes, sizeof(desc->storage_bytes));
        AppMetadata_CrcUpdateFloat(&crc, desc->gain);
        AppMetadata_CrcUpdateFloat(&crc, desc->offset);
        crc = AppMetadata_Crc32Update(crc, &desc->rate_hz, sizeof(desc->rate_hz));
        crc = AppMetadata_Crc32Update(crc, &desc->flags, sizeof(desc->flags));
        AppMetadata_CrcUpdateString(&crc, desc->name);
        AppMetadata_CrcUpdateString(&crc, desc->unit);
        AppMetadata_CrcUpdateString(&crc, desc->path);
        AppMetadata_CrcUpdateString(&crc, desc->description);
        AppMetadata_CrcUpdateFloat(&crc, desc->default_value);
        AppMetadata_CrcUpdateFloat(&crc, desc->minimum_value);
        AppMetadata_CrcUpdateFloat(&crc, desc->maximum_value);
    }
    AppMetadata_CrcUpdateString(&crc, s_version);
    AppMetadata_CrcUpdateString(&crc, APP_METADATA_DEVICE_ID);
    AppMetadata_CrcUpdateString(&crc, APP_METADATA_DEVICE_ROLE);
    return crc ^ 0xFFFFFFFFu;
}

const char *AppMetadata_GetVersionString(void)
{
    return s_version;
}

uint32_t AppMetadata_ComputeCrc32(const void *data, size_t length)
{
    uint32_t crc = 0xFFFFFFFFu;
    crc = AppMetadata_Crc32Update(crc, data, length);
    return crc ^ 0xFFFFFFFFu;
}

void AppMetadata_GetInfo(app_metadata_info_t *info)
{
    if (info == NULL) {
        return;
    }
    size_t count = 0u;
    (void)AppMetadata_GetVariables(&count);
    info->device_id = APP_METADATA_DEVICE_ID;
    info->device_role = APP_METADATA_DEVICE_ROLE;
    info->version = s_version;
    info->project_crc = AppMetadata_GetProjectCrc32();
    info->variable_count = count;
}
