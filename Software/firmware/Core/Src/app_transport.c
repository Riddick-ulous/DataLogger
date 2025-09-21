#include "app_transport.h"
#include "app_time.h"

#include <string.h>

#define APP_TRANSPORT_HEARTBEAT_TIMEOUT_MS 1500u

static app_transport_status_t s_status = {
    .state = APP_TRANSPORT_STATE_IDLE,
    .last_heartbeat_ms = 0u,
    .negotiated_features = 0u,
    .last_command = 0u,
    .error_code = APP_TRANSPORT_ERROR_NONE,
    .frames_sent = 0u,
    .frames_dropped = 0u
};

static app_transport_log_config_t s_config = {
    .crc = 0u,
    .channel_count = 0u,
    .revision = 0u,
    .last_update_ms = 0u,
    .pending = false
};

static uint32_t read_u32(const uint8_t *data)
{
    return (uint32_t)data[0]
        | ((uint32_t)data[1] << 8)
        | ((uint32_t)data[2] << 16)
        | ((uint32_t)data[3] << 24);
}

static uint16_t read_u16(const uint8_t *data)
{
    return (uint16_t)(data[0] | ((uint16_t)data[1] << 8));
}

void AppTransport_Init(void)
{
    memset(&s_status, 0, sizeof(s_status));
    s_status.state = APP_TRANSPORT_STATE_IDLE;
    s_status.last_heartbeat_ms = AppTime_GetTickMs();
    s_status.error_code = APP_TRANSPORT_ERROR_NONE;
    memset(&s_config, 0, sizeof(s_config));
    s_config.pending = false;
}

void AppTransport_Service(void)
{
    uint32_t now = AppTime_GetTickMs();
    if (s_status.state != APP_TRANSPORT_STATE_IDLE) {
        if ((uint32_t)(now - s_status.last_heartbeat_ms) > APP_TRANSPORT_HEARTBEAT_TIMEOUT_MS) {
            s_status.state = APP_TRANSPORT_STATE_ERROR;
            s_status.error_code = APP_TRANSPORT_ERROR_TIMEOUT;
        }
    }
}

void AppTransport_HandleCommand(uint8_t command_id, const uint8_t *payload, uint16_t length)
{
    uint32_t now = AppTime_GetTickMs();
    s_status.last_heartbeat_ms = now;
    s_status.last_command = command_id;

    switch (command_id) {
    case APP_TRANSPORT_CMD_HELLO:
        s_status.state = APP_TRANSPORT_STATE_CONNECTED;
        s_status.error_code = APP_TRANSPORT_ERROR_NONE;
        break;

    case APP_TRANSPORT_CMD_UPLOAD_CONFIG:
        if (payload != NULL && length >= 6u) {
            s_config.crc = read_u32(payload);
            s_config.channel_count = read_u16(payload + 4u);
            s_config.revision = (length >= 8u) ? read_u16(payload + 6u) : 0u;
            s_config.last_update_ms = now;
            s_config.pending = true;
            s_status.negotiated_features |= 0x0001u;
            s_status.error_code = APP_TRANSPORT_ERROR_NONE;
        } else {
            s_status.state = APP_TRANSPORT_STATE_ERROR;
            s_status.error_code = APP_TRANSPORT_ERROR_PROTOCOL;
        }
        break;

    case APP_TRANSPORT_CMD_START_STREAM:
        if (s_status.state == APP_TRANSPORT_STATE_CONNECTED || s_status.state == APP_TRANSPORT_STATE_STREAMING) {
            s_status.state = APP_TRANSPORT_STATE_STREAMING;
            s_status.error_code = APP_TRANSPORT_ERROR_NONE;
            s_status.negotiated_features |= 0x0002u;
            s_config.pending = false;
        }
        break;

    case APP_TRANSPORT_CMD_STOP_STREAM:
        s_status.state = APP_TRANSPORT_STATE_CONNECTED;
        s_status.error_code = APP_TRANSPORT_ERROR_NONE;
        break;

    case APP_TRANSPORT_CMD_HEARTBEAT:
        s_status.error_code = APP_TRANSPORT_ERROR_NONE;
        if (payload != NULL && length >= 4u) {
            s_status.negotiated_features = read_u32(payload);
        }
        break;

    default:
        s_status.state = APP_TRANSPORT_STATE_ERROR;
        s_status.error_code = APP_TRANSPORT_ERROR_UNSUPPORTED;
        break;
    }
}

void AppTransport_PublishStatus(void)
{
    /* Placeholder: SPI TX builder will be implemented alongside transport layer. */
}

app_transport_status_t AppTransport_GetStatus(void)
{
    return s_status;
}

bool AppTransport_GetLogConfig(app_transport_log_config_t *config)
{
    if (config == NULL) {
        return false;
    }
    *config = s_config;
    return s_config.pending;
}

void AppTransport_ClearLogConfig(void)
{
    s_config.crc = 0u;
    s_config.channel_count = 0u;
    s_config.revision = 0u;
    s_config.last_update_ms = 0u;
    s_config.pending = false;
}

void AppTransport_UpdateFrameStats(uint32_t frames_sent, uint32_t frames_dropped)
{
    s_status.frames_sent = frames_sent;
    s_status.frames_dropped = frames_dropped;
}