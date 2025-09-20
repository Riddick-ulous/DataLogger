#include "app_metadata.h"

#include <string.h>

static const app_variable_descriptor_t s_variables[] = {
    { .id = 0x0001u, .name = "stm.systime_ms", .type = APP_VAR_TYPE_UINT32, .storage_bytes = 4u, .gain = 1.0f, .offset = 0.0f, .rate_hz = 100u, .flags = APP_METADATA_FLAG_LOGGABLE, .unit = "ms" },
    { .id = 0x0002u, .name = "stm.loop_usage_1ms", .type = APP_VAR_TYPE_UINT16, .storage_bytes = 2u, .gain = 0.1f, .offset = 0.0f, .rate_hz = 10u, .flags = APP_METADATA_FLAG_LOGGABLE, .unit = "percent" },
    { .id = 0x0003u, .name = "stm.loop_usage_10ms", .type = APP_VAR_TYPE_UINT16, .storage_bytes = 2u, .gain = 0.1f, .offset = 0.0f, .rate_hz = 10u, .flags = APP_METADATA_FLAG_LOGGABLE, .unit = "percent" },
    { .id = 0x0100u, .name = "stm.parameter.demo", .type = APP_VAR_TYPE_UINT16, .storage_bytes = 2u, .gain = 1.0f, .offset = 0.0f, .rate_hz = 10u, .flags = APP_METADATA_FLAG_LOGGABLE | APP_METADATA_FLAG_WRITABLE, .unit = "raw" }
};

static const char *s_version = "0.1.0";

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

const app_variable_descriptor_t *AppMetadata_GetVariables(size_t *count)
{
    if (count) {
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
        crc = AppMetadata_Crc32Update(crc, &desc->gain, sizeof(desc->gain));
        crc = AppMetadata_Crc32Update(crc, &desc->offset, sizeof(desc->offset));
        crc = AppMetadata_Crc32Update(crc, &desc->rate_hz, sizeof(desc->rate_hz));
        crc = AppMetadata_Crc32Update(crc, &desc->flags, sizeof(desc->flags));
        if (desc->name) {
            crc = AppMetadata_Crc32Update(crc, desc->name, strlen(desc->name));
        }
        if (desc->unit) {
            crc = AppMetadata_Crc32Update(crc, desc->unit, strlen(desc->unit));
        }
    }
    crc = AppMetadata_Crc32Update(crc, s_version, strlen(s_version));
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
