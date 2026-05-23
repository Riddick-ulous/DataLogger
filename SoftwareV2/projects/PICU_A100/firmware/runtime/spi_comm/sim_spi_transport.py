from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum

from spi_comm.protocol import ResponseCode, encode_response
from spi_comm.stm32_simulator import STM32Simulator
from spi_comm.stm_transport import StmTimeoutError, StmTransport


class SimulatedFault(str, Enum):
    NONE = "none"
    TIMEOUT = "timeout"
    CRC_ERROR = "crc_error"
    BUSY = "busy"
    INVALID_LENGTH = "invalid_length"


@dataclass
class SimSpiTransport(StmTransport):
    simulator: STM32Simulator
    timeout_s: float = 1.0
    _next_fault: SimulatedFault = field(init=False, default=SimulatedFault.NONE, repr=False)
    _fault_lock: threading.Lock = field(init=False, default_factory=threading.Lock, repr=False)

    def inject_fault_once(self, fault: SimulatedFault) -> None:
        with self._fault_lock:
            self._next_fault = fault

    def transfer(self, tx: bytes) -> bytes:
        fault = self._consume_fault()
        if fault == SimulatedFault.TIMEOUT:
            raise StmTimeoutError("simulated SPI timeout")
        if not self.simulator.is_running:
            self.simulator.start()
        response = self.simulator.submit(tx, timeout=self.timeout_s)
        if fault == SimulatedFault.BUSY:
            return encode_response(ResponseCode.BUSY, message="simulated busy response")
        if fault == SimulatedFault.CRC_ERROR:
            return self._corrupt_crc(response)
        if fault == SimulatedFault.INVALID_LENGTH:
            return self._corrupt_length(response)
        return response

    def close(self) -> None:
        """No-op; simulator lifecycle is controlled externally."""

    def _consume_fault(self) -> SimulatedFault:
        with self._fault_lock:
            fault = self._next_fault
            self._next_fault = SimulatedFault.NONE
        return fault

    @staticmethod
    def _corrupt_crc(packet: bytes) -> bytes:
        if not packet:
            return packet
        return packet[:-1] + bytes([(packet[-1] + 1) & 0xFF])

    @staticmethod
    def _corrupt_length(packet: bytes) -> bytes:
        if len(packet) < 4:
            return packet + b"\x00"
        tampered = bytearray(packet)
        tampered[2] = (tampered[2] + 1) & 0xFF
        return bytes(tampered)
