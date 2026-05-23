from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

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
class StmServiceClient:
    transport: Any
    _sequence: int = field(init=False, default=0, repr=False)

    def enter_bootloader(self) -> dict:
        return self._request(CommandId.ENTER_BOOTLOADER)

    def exit_bootloader(self) -> dict:
        return self._request(CommandId.EXIT_BOOTLOADER)

    def boot_get_info(self) -> dict:
        return self._request(CommandId.BOOT_GET_INFO)

    def boot_flash_begin(self) -> dict:
        return self._request(CommandId.BOOT_FLASH_BEGIN)

    def boot_flash_write_chunk(self, chunk_hex: str = "") -> dict:
        return self._request(CommandId.BOOT_FLASH_WRITE_CHUNK, {"chunk_hex": chunk_hex})

    def boot_flash_verify(self) -> dict:
        return self._request(CommandId.BOOT_FLASH_VERIFY)

    def boot_reboot_to_app(self) -> dict:
        return self._request(CommandId.BOOT_REBOOT_TO_APP)

    def _request(self, command_id: CommandId, payload: Optional[Mapping[str, Any]] = None) -> dict:
        frame = SpiFrame(
            bus_id=SpiBusId.SPI2_SERVICE,
            command_id=command_id,
            sequence_number=self._next_sequence(),
            payload=encode_payload(payload),
        )
        response = self.transport.transfer(SpiBusId.SPI2_SERVICE, encode_frame(frame))
        try:
            decoded = decode_frame(response)
            body = decode_payload(decoded.payload)
        except Exception as exc:
            raise StmProtocolError(str(exc)) from exc
        if decoded.response_status == ResponseStatus.BUSY:
            raise StmBusyError(body.get("reason", "STM32 busy"))
        if decoded.response_status != ResponseStatus.OK:
            raise StmProtocolError(body.get("reason", "service command failed"))
        return body

    def _next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence
