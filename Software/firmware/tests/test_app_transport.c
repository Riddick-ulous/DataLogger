#include "app_transport.h"
#include "support/app_time_stub.h"

#include <assert.h>
#include <string.h>

static void advance_time_ms(uint32_t delta)
{
    uint32_t current = AppTimeStub_GetTick();
    AppTimeStub_SetTick(current + delta);
}

int main(void)
{
    AppTimeStub_SetTick(0u);
    AppTimeStub_SetMicroseconds(0u);

    AppTransport_Init();
    app_transport_status_t status = AppTransport_GetStatus();
    assert(status.state == APP_TRANSPORT_STATE_IDLE);
    assert(status.error_code == APP_TRANSPORT_ERROR_NONE);

    AppTransport_HandleCommand(APP_TRANSPORT_CMD_HELLO, NULL, 0u);
    status = AppTransport_GetStatus();
    assert(status.state == APP_TRANSPORT_STATE_CONNECTED);
    assert(status.last_command == APP_TRANSPORT_CMD_HELLO);

    uint8_t cfg_payload[8] = {0x34, 0x12, 0xCD, 0xAB, 0x08, 0x00, 0x01, 0x00};
    AppTransport_HandleCommand(APP_TRANSPORT_CMD_UPLOAD_CONFIG, cfg_payload, sizeof(cfg_payload));
    app_transport_log_config_t cfg = {0};
    bool pending = AppTransport_GetLogConfig(&cfg);
    assert(pending == true);
    assert(cfg.crc == 0xABCD1234u);
    assert(cfg.channel_count == 8u);
    assert(cfg.revision == 1u);

    AppTransport_HandleCommand(APP_TRANSPORT_CMD_START_STREAM, NULL, 0u);
    status = AppTransport_GetStatus();
    assert(status.state == APP_TRANSPORT_STATE_STREAMING);
    pending = AppTransport_GetLogConfig(&cfg);
    assert(pending == false);

    AppTransport_HandleCommand(APP_TRANSPORT_CMD_HEARTBEAT, NULL, 0u);
    status = AppTransport_GetStatus();
    assert(status.error_code == APP_TRANSPORT_ERROR_NONE);

    AppTransport_UpdateFrameStats(123u, 4u);
    status = AppTransport_GetStatus();
    assert(status.frames_sent == 123u);
    assert(status.frames_dropped == 4u);

    advance_time_ms(2000u);
    AppTransport_Service();
    status = AppTransport_GetStatus();
    assert(status.state == APP_TRANSPORT_STATE_ERROR);
    assert(status.error_code == APP_TRANSPORT_ERROR_TIMEOUT);

    AppTransport_HandleCommand(APP_TRANSPORT_CMD_STOP_STREAM, NULL, 0u);
    status = AppTransport_GetStatus();
    assert(status.state == APP_TRANSPORT_STATE_CONNECTED);

    AppTransport_HandleCommand(0xFFu, NULL, 0u);
    status = AppTransport_GetStatus();
    assert(status.state == APP_TRANSPORT_STATE_ERROR);
    assert(status.error_code == APP_TRANSPORT_ERROR_UNSUPPORTED);

    AppTransport_ClearLogConfig();
    pending = AppTransport_GetLogConfig(&cfg);
    assert(pending == false);
    assert(cfg.channel_count == 0u);

    return 0;
}
