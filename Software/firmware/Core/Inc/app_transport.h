#ifndef APP_TRANSPORT_H
#define APP_TRANSPORT_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    APP_TRANSPORT_STATE_IDLE = 0,
    APP_TRANSPORT_STATE_CONNECTED,
    APP_TRANSPORT_STATE_STREAMING,
    APP_TRANSPORT_STATE_ERROR
} app_transport_state_t;

typedef enum {
    APP_TRANSPORT_CMD_HELLO = 0x01u,
    APP_TRANSPORT_CMD_START_STREAM = 0x02u,
    APP_TRANSPORT_CMD_STOP_STREAM = 0x03u,
    APP_TRANSPORT_CMD_UPLOAD_CONFIG = 0x10u,
    APP_TRANSPORT_CMD_HEARTBEAT = 0x7Eu
} app_transport_command_t;

typedef enum {
    APP_TRANSPORT_ERROR_NONE = 0,
    APP_TRANSPORT_ERROR_PROTOCOL = 1,
    APP_TRANSPORT_ERROR_TIMEOUT = 2,
    APP_TRANSPORT_ERROR_UNSUPPORTED = 3
} app_transport_error_t;

typedef struct {
    uint32_t crc;
    uint16_t channel_count;
    uint16_t revision;
    uint32_t last_update_ms;
    bool pending;
} app_transport_log_config_t;

typedef struct {
    app_transport_state_t state;
    uint32_t last_heartbeat_ms;
    uint32_t negotiated_features;
    uint8_t last_command;
    uint8_t error_code;
    uint16_t reserved;
    uint32_t frames_sent;
    uint32_t frames_dropped;
} app_transport_status_t;

void AppTransport_Init(void);
void AppTransport_Service(void);
void AppTransport_HandleCommand(uint8_t command_id, const uint8_t *payload, uint16_t length);
void AppTransport_PublishStatus(void);
app_transport_status_t AppTransport_GetStatus(void);

bool AppTransport_GetLogConfig(app_transport_log_config_t *config);
void AppTransport_ClearLogConfig(void);
void AppTransport_UpdateFrameStats(uint32_t frames_sent, uint32_t frames_dropped);

#endif /* APP_TRANSPORT_H */