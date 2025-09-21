#ifndef APP_METADATA_H
#define APP_METADATA_H

#include <stddef.h>
#include <stdint.h>

#define APP_METADATA_FLAG_LOGGABLE 0x01u
#define APP_METADATA_FLAG_WRITABLE 0x02u
#define APP_METADATA_FLAG_DIAGNOSTIC 0x04u

typedef enum {
    APP_VAR_TYPE_UINT8 = 0,
    APP_VAR_TYPE_UINT16,
    APP_VAR_TYPE_UINT32,
    APP_VAR_TYPE_INT32,
    APP_VAR_TYPE_FLOAT,
    APP_VAR_TYPE_COUNT
} app_var_type_t;

typedef struct {
    uint16_t id;
    const char *name;
    app_var_type_t type;
    uint8_t storage_bytes;
    float gain;
    float offset;
    uint16_t rate_hz;
    uint8_t flags;
    const char *unit;
    const char *path;
    const char *description;
    float default_value;
    float minimum_value;
    float maximum_value;
} app_variable_descriptor_t;

typedef struct {
    const char *device_id;
    const char *device_role;
    const char *version;
    uint32_t project_crc;
    size_t variable_count;
} app_metadata_info_t;

const app_variable_descriptor_t *AppMetadata_GetVariables(size_t *count);
uint32_t AppMetadata_GetProjectCrc32(void);
const char *AppMetadata_GetVersionString(void);
uint32_t AppMetadata_ComputeCrc32(const void *data, size_t length);
void AppMetadata_GetInfo(app_metadata_info_t *info);

#endif /* APP_METADATA_H */
