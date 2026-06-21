from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

from spi_comm.spi_protocol import (
    CommandId,
    ResponseStatus,
    SpiBusId,
    SpiProtocolError,
    decode_frame,
    decode_payload,
    encode_frame,
    encode_payload,
    SpiFrame,
)
from spi_comm.stm_transport import StmBusyError, StmProtocolError


@dataclass
class StmControlClient:
    transport: Any
    _sequence: int = field(init=False, default=0, repr=False)

    def get_status(self) -> dict:
        return self._request(CommandId.GET_STATUS)

    def get_protocol_version(self) -> dict:
        return self._request(CommandId.GET_PROTOCOL_VERSION)

    def heartbeat(self) -> dict:
        return self._request(CommandId.HEARTBEAT)

    def start_logging(self) -> dict:
        return self._request(CommandId.START_LOGGING)

    def stop_logging(self) -> dict:
        return self._request(CommandId.STOP_LOGGING)

    def set_can_filter(self, filter_id: int, mask: int) -> dict:
        return self._request(CommandId.SET_CAN_FILTER, {"filter_id": filter_id, "mask": mask})

    def read_gpio(self) -> dict:
        return self._request(CommandId.READ_GPIO)

    def write_gpio(self, **signals: bool) -> dict:
        return self._request(CommandId.WRITE_GPIO, signals)

    def read_adc(self, channels: Optional[list] = None) -> dict:
        return self._request(CommandId.READ_ADC, {"channels": channels or []})

    def get_error_status(self) -> dict:
        return self._request(CommandId.GET_ERROR_STATUS)

    def set_telemetry_config(self, config: dict) -> dict:
        return self._request(CommandId.SET_TELEMETRY_CONFIG, config)

    def get_can_status(self) -> dict:
        return self._request(CommandId.GET_CAN_STATUS)

    def apply_can_routing_config(self, config: dict) -> dict:
        return self._request(CommandId.APPLY_CAN_ROUTING_CONFIG, config)

    def get_can_routing_status(self) -> dict:
        return self._request(CommandId.GET_CAN_ROUTING_STATUS)

    def _request(self, command_id: CommandId, payload: Optional[Mapping[str, Any]] = None) -> dict:
        frame = SpiFrame(
            bus_id=SpiBusId.SPI0_CONTROL,
            command_id=command_id,
            sequence_number=self._next_sequence(),
            payload=encode_payload(payload),
        )
        response = self.transport.transfer(SpiBusId.SPI0_CONTROL, encode_frame(frame))
        try:
            decoded = decode_frame(response)
            body = decode_payload(decoded.payload)
        except Exception as exc:
            raise StmProtocolError(str(exc)) from exc
        if decoded.response_status == ResponseStatus.BUSY:
            raise StmBusyError(body.get("reason", "STM32 busy"))
        if decoded.response_status != ResponseStatus.OK:
            raise StmProtocolError(body.get("reason", "control command failed"))
        return body

    def _next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence
