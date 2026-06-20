from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Optional

from spi_comm.spi_protocol import ResponseStatus, SpiBusId, build_response, decode_frame
from spi_comm.stm_multi_spi_simulator import STM32MultiSpiSimulator
from spi_comm.stm_transport import StmBusyError, StmProtocolError, StmTimeoutError
from spi_comm.traffic_monitor import SpiTrafficRecorder


class TransportFault(str, Enum):
    NONE = "none"
    TIMEOUT = "timeout"
    CRC_ERROR = "crc_error"
    BUSY = "busy"
    DROP_RESPONSE = "drop_response"
    DELAY = "delay"


@dataclass
class MultiSpiTransport:
    simulator: STM32MultiSpiSimulator
    timeout_s: float = 1.0
    delay_s: float = 0.0
    traffic_recorder: Optional[SpiTrafficRecorder] = None
    _faults: Dict[SpiBusId, TransportFault] = field(init=False, default_factory=dict, repr=False)

    def inject_fault_once(self, bus_id: SpiBusId, fault: TransportFault) -> None:
        self._faults[bus_id] = fault

    def transfer(self, bus: SpiBusId, tx: bytes) -> bytes:
        start = time.perf_counter()
        if self.traffic_recorder:
            self.traffic_recorder.record_packet(bus, "tx", tx)
        fault = self._faults.pop(bus, TransportFault.NONE)
        try:
            if fault == TransportFault.TIMEOUT:
                raise StmTimeoutError("simulated SPI timeout on %s" % bus.name)
            if fault == TransportFault.DELAY:
                time.sleep(self.timeout_s + max(self.delay_s, 0.05))
            if not self.simulator.is_running:
                self.simulator.start()
            response = self.simulator.submit(bus, tx, timeout=self.timeout_s)
            if fault == TransportFault.DROP_RESPONSE:
                raise StmTimeoutError("simulated dropped response on %s" % bus.name)
            if fault == TransportFault.BUSY:
                request = decode_frame(tx)
                response = build_response(request=request, status=ResponseStatus.BUSY, payload={"reason": "simulated busy"})
            if fault == TransportFault.CRC_ERROR:
                response = self._corrupt_crc(response)
            if self.traffic_recorder:
                latency_ms = (time.perf_counter() - start) * 1000.0
                self.traffic_recorder.record_packet(bus, "rx", response, latency_ms=latency_ms)
            return response
        except Exception as exc:
            if self.traffic_recorder:
                latency_ms = (time.perf_counter() - start) * 1000.0
                self.traffic_recorder.record_error(bus, "error", str(exc), packet=tx, latency_ms=latency_ms)
            raise

    def close(self) -> None:
        """Transport does not own simulator lifecycle."""

    @staticmethod
    def _corrupt_crc(packet: bytes) -> bytes:
        if not packet:
            return packet
        tampered = bytearray(packet)
        tampered[-1] = (tampered[-1] + 1) & 0xFF
        return bytes(tampered)
