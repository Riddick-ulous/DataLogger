from __future__ import annotations

from dataclasses import dataclass

from spi_comm.spi_protocol import SpiBusId


@dataclass
class RealMultiSpiTransport:
    control_device: str = "/dev/spidev0.0"
    data_device: str = "/dev/spidev0.1"
    service_device: str = "/dev/spidev0.2"
    timeout_s: float = 1.0

    def transfer(self, bus: SpiBusId, tx: bytes) -> bytes:
        raise NotImplementedError(
            "RealMultiSpiTransport is a stub. TODO: bind each SpiBusId to a real spidev device, "
            "toggle GPIO/reset lines, and perform the synchronous transfer."
        )

    def close(self) -> None:
        """Placeholder for future multi-bus spidev cleanup."""
