from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from spi_comm.spi_protocol import SpiBusId
from spi_comm.traffic_monitor import SpiTrafficRecorder


@dataclass
class RealMultiSpiTransport:
    control_device: str = "/dev/spidev0.0"
    data_device: str = "/dev/spidev0.1"
    service_device: str = "/dev/spidev0.2"
    timeout_s: float = 1.0
    traffic_recorder: Optional[SpiTrafficRecorder] = None

    def transfer(self, bus: SpiBusId, tx: bytes) -> bytes:
        if self.traffic_recorder:
            self.traffic_recorder.record_packet(bus, "tx", tx)
            self.traffic_recorder.record_error(
                bus,
                "error",
                "RealMultiSpiTransport is not implemented",
                packet=tx,
                latency_ms=0.0,
            )
        raise NotImplementedError(
            "RealMultiSpiTransport is a stub. TODO: bind each SpiBusId to a real spidev device, "
            "toggle GPIO/reset lines, and perform the synchronous transfer."
        )

    def close(self) -> None:
        """Placeholder for future multi-bus spidev cleanup."""
