from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from spi_comm.can_types import CanFrame


class CanTransportError(RuntimeError):
    """Base error for CAN transport problems."""


class CanTransportUnavailableError(CanTransportError):
    """Raised when the CAN backend is requested but unavailable."""


class CanTransport(ABC):
    @abstractmethod
    def send_frame(self, frame: CanFrame) -> None:
        """Send a CAN frame."""

    @abstractmethod
    def receive_frame(self, timeout: Optional[float] = None) -> Optional[CanFrame]:
        """Receive a CAN frame or return None on timeout."""

    def close(self) -> None:
        """Optional cleanup hook."""
