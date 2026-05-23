from __future__ import annotations

from abc import ABC, abstractmethod


class StmTransportError(RuntimeError):
    """Base error for STM transport problems."""


class StmTimeoutError(StmTransportError):
    """Raised when the STM transport does not answer in time."""


class StmProtocolError(StmTransportError):
    """Raised when the STM transport returns malformed data."""


class StmBusyError(StmTransportError):
    """Raised when the STM backend signals a temporary busy state."""


class StmTransport(ABC):
    @abstractmethod
    def transfer(self, tx: bytes) -> bytes:
        """Perform a synchronous transport transfer."""
