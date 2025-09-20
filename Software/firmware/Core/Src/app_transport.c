#include "app_transport.h"
#include "app_time.h"

static app_transport_status_t s_status = {
    .state = APP_TRANSPORT_STATE_IDLE,
    .last_heartbeat_ms = 0u,
    .negotiated_features = 0u
};

void AppTransport_Init(void)
{
    s_status.state = APP_TRANSPORT_STATE_IDLE;
    s_status.last_heartbeat_ms = AppTime_GetTickMs();
    s_status.negotiated_features = 0u;
}

void AppTransport_Service(void)
{
    uint32_t now = AppTime_GetTickMs();
    if ((uint32_t)(now - s_status.last_heartbeat_ms) > 1000u) {
        s_status.last_heartbeat_ms = now;
    }
}

void AppTransport_HandleCommand(uint8_t command_id, const uint8_t *payload, uint16_t length)
{
    (void)payload;
    (void)length;
    switch (command_id) {
        case 0x01u:
            s_status.state = APP_TRANSPORT_STATE_CONNECTED;
            break;
        case 0x02u:
            s_status.state = APP_TRANSPORT_STATE_STREAMING;
            break;
        case 0x03u:
            s_status.state = APP_TRANSPORT_STATE_IDLE;
            break;
        default:
            s_status.state = APP_TRANSPORT_STATE_ERROR;
            break;
    }
    s_status.last_heartbeat_ms = AppTime_GetTickMs();
}

void AppTransport_PublishStatus(void)
{
    /* TODO: Encode status frame for host. */
}

app_transport_status_t AppTransport_GetStatus(void)
{
    return s_status;
}
