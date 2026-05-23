from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from spi_comm.can_transport import CanFrame, CanTransport, CanTransportUnavailableError


@dataclass
class SocketCanTransport(CanTransport):
    channel: str = "vcan0"
    interface: str = "socketcan"
    _bus: Optional[Any] = field(init=False, default=None, repr=False)

    def _ensure_bus(self) -> Any:
        if self._bus is not None:
            return self._bus
        try:
            import can  # type: ignore
        except ImportError as exc:
            raise CanTransportUnavailableError(
                "python-can is not installed. Install it to use SocketCanTransport on vcan0 or real CAN hardware."
            ) from exc
        self._bus = can.Bus(channel=self.channel, interface=self.interface)
        return self._bus

    def send_frame(self, frame: CanFrame) -> None:
        bus = self._ensure_bus()
        import can  # type: ignore

        message = can.Message(
            arbitration_id=frame.arbitration_id,
            data=frame.data,
            is_extended_id=frame.is_extended_id,
        )
        bus.send(message)

    def receive_frame(self, timeout: Optional[float] = None) -> Optional[CanFrame]:
        bus = self._ensure_bus()
        message = bus.recv(timeout=timeout)
        if message is None:
            return None
        return CanFrame(
            arbitration_id=int(message.arbitration_id),
            data=bytes(message.data),
            is_extended_id=bool(message.is_extended_id),
        )

    def close(self) -> None:
        if self._bus is not None:
            self._bus.shutdown()
            self._bus = None
