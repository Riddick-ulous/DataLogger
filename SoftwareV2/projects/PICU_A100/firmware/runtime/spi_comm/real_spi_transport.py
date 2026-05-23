from __future__ import annotations

from dataclasses import dataclass

from spi_comm.stm_transport import StmTransport


@dataclass
class RealSpiTransport(StmTransport):
    device: str = "/dev/spidev0.0"
    speed_hz: int = 1000000
    mode: int = 0
    timeout_s: float = 1.0

    def transfer(self, tx: bytes) -> bytes:
        raise NotImplementedError(
            "RealSpiTransport is currently a stub. TODO: open /dev/spidevX.Y, configure mode/speed, "
            "perform the synchronous transfer and map hardware/protocol errors onto the StmTransport exceptions."
        )

    def close(self) -> None:
        """Placeholder for future spidev cleanup."""
