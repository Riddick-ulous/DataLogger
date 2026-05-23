from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from spi_comm.protocol import CommandId, ResponseCode, decode_response, encode_request
from spi_comm.stm_transport import StmBusyError, StmProtocolError, StmTimeoutError, StmTransport


@dataclass
class SpiCommLayer:
    """Device-internal facade over the STM SPI transport."""

    transport: StmTransport

    def get_status(self) -> dict[str, Any]:
        return self._exchange(CommandId.GET_STATUS)

    def start_logging(self) -> dict[str, Any]:
        return self._exchange(CommandId.START_LOGGING)

    def stop_logging(self) -> dict[str, Any]:
        return self._exchange(CommandId.STOP_LOGGING)

    def set_can_filter(self, filter_id: int, mask: int) -> dict[str, Any]:
        return self._exchange(CommandId.SET_CAN_FILTER, {"filter_id": filter_id, "mask": mask})

    def read_can_frame(self) -> dict[str, Any]:
        return self._exchange(CommandId.READ_CAN_FRAME)

    def close(self) -> None:
        if hasattr(self.transport, "close"):
            self.transport.close()  # type: ignore[call-arg]

    def _exchange(self, command: CommandId, payload: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        tx = encode_request(command, payload)
        try:
            raw_response = self.transport.transfer(tx)
            packet = decode_response(raw_response)
        except StmTimeoutError:
            raise
        except StmBusyError:
            raise
        except Exception as exc:
            if isinstance(exc, (StmProtocolError, StmTimeoutError, StmBusyError)):
                raise
            raise StmProtocolError("failed to decode STM response: %s" % exc) from exc
        if packet.code == ResponseCode.BUSY:
            raise StmBusyError(packet.message or "STM32 backend is busy")
        if packet.code != ResponseCode.OK:
            raise StmProtocolError(packet.message or "STM32 backend returned an error")
        return packet.payload
