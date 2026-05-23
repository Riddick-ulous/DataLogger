from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


class CanTransportError(RuntimeError):
    """Base error for CAN transport problems."""


class CanTransportUnavailableError(CanTransportError):
    """Raised when the CAN backend is requested but unavailable."""


@dataclass
class CanFrame:
    arbitration_id: int
    data: bytes
    is_extended_id: bool = False


class CanTransport(ABC):
    @abstractmethod
    def send_frame(self, frame: CanFrame) -> None:
        """Send a CAN frame."""

    @abstractmethod
    def receive_frame(self, timeout: Optional[float] = None) -> Optional[CanFrame]:
        """Receive a CAN frame or return None on timeout."""

    def close(self) -> None:
        """Optional cleanup hook."""
