from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List

from spi_comm.can_types import CanFrame, decode_can_batch, encode_can_batch
from spi_comm.spi_protocol import (
    CommandId,
    ResponseStatus,
    SpiBusId,
    decode_frame,
    decode_payload,
    encode_frame,
    encode_payload,
    SpiFrame,
)
from spi_comm.stm_transport import StmBusyError, StmProtocolError


@dataclass
class StmDataClient:
    transport: Any
    _sequence: int = field(init=False, default=0, repr=False)

    def read_can_rx_batch(self, batch_size: int = 16) -> dict:
        response = self._request(CommandId.READ_CAN_RX_BATCH, {"batch_size": batch_size})
        if response.get("batch_hex"):
            frames = decode_can_batch(bytes.fromhex(str(response.get("batch_hex"))))
            response["frames"] = [frame.to_dict() for frame in frames]
        return response

    def write_can_tx_batch(self, frames: List[CanFrame]) -> dict:
        return self._request(CommandId.WRITE_CAN_TX_BATCH, {"batch_hex": encode_can_batch(frames).hex()})

    def get_data_queue_status(self) -> dict:
        return self._request(CommandId.GET_DATA_QUEUE_STATUS)

    def clear_can_queues(self) -> dict:
        return self._request(CommandId.CLEAR_CAN_QUEUES)

    def read_telemetry_batch(self, batch_size: int = 64) -> dict:
        return self._request(CommandId.READ_TELEMETRY_BATCH, {"batch_size": batch_size})

    def _request(self, command_id: CommandId, payload: dict = None) -> dict:
        frame = SpiFrame(
            bus_id=SpiBusId.SPI1_DATA,
            command_id=command_id,
            sequence_number=self._next_sequence(),
            payload=encode_payload(payload),
        )
        response = self.transport.transfer(SpiBusId.SPI1_DATA, encode_frame(frame))
        try:
            decoded = decode_frame(response)
            body = decode_payload(decoded.payload)
        except Exception as exc:
            raise StmProtocolError(str(exc)) from exc
        if decoded.response_status == ResponseStatus.BUSY:
            raise StmBusyError(body.get("reason", "STM32 busy"))
        if decoded.response_status != ResponseStatus.OK:
            raise StmProtocolError(body.get("reason", "data command failed"))
        return body

    def _next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence
