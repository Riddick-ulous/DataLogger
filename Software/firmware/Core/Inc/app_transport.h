#ifndef APP_TRANSPORT_H
#define APP_TRANSPORT_H

#include <stdint.h>

typedef enum {
    APP_TRANSPORT_STATE_IDLE = 0,
    APP_TRANSPORT_STATE_CONNECTED,
    APP_TRANSPORT_STATE_STREAMING,
    APP_TRANSPORT_STATE_ERROR
} app_transport_state_t;

typedef struct {
    app_transport_state_t state;
    uint32_t last_heartbeat_ms;
    uint32_t negotiated_features;
} app_transport_status_t;

void AppTransport_Init(void);
void AppTransport_Service(void);
void AppTransport_HandleCommand(uint8_t command_id, const uint8_t *payload, uint16_t length);
void AppTransport_PublishStatus(void);
app_transport_status_t AppTransport_GetStatus(void);

#endif /* APP_TRANSPORT_H */
