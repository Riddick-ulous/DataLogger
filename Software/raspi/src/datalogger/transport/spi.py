from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol, runtime_checkable

try:
    import spidev  # type: ignore
except ImportError:  # pragma: no cover - optional dependency
    spidev = None  # type: ignore


@runtime_checkable
class SpiBackend(Protocol):
    def open(self, bus: int, device: int) -> None: ...
    def close(self) -> None: ...
    def xfer2(self, data: list[int], speed_hz: int, delay_usec: int) -> list[int]: ...


@dataclass
class SpiSettings:
    bus: int = 0
    device: int = 0
    max_speed_hz: int = 5_000_000
    mode: int = 0
    bits_per_word: int = 8


class SpiBridge:
    def __init__(self, settings: SpiSettings | None = None, backend: SpiBackend | None = None) -> None:
        self.settings = settings or SpiSettings()
        self._backend = backend or self._create_backend()
        self._opened = False

    def _create_backend(self) -> SpiBackend:
        if spidev is None:
            raise RuntimeError("spidev module not available; provide a backend for testing")
        backend = spidev.SpiDev()
        return backend  # type: ignore[return-value]

    def open(self) -> None:
        if self._opened:
            return
        self._backend.open(self.settings.bus, self.settings.device)
        if hasattr(self._backend, "max_speed_hz"):
            self._backend.max_speed_hz = self.settings.max_speed_hz  # type: ignore[attr-defined]
        if hasattr(self._backend, "mode"):
            self._backend.mode = self.settings.mode  # type: ignore[attr-defined]
        if hasattr(self._backend, "bits_per_word"):
            self._backend.bits_per_word = self.settings.bits_per_word  # type: ignore[attr-defined]
        self._opened = True

    def close(self) -> None:
        if self._opened:
            self._backend.close()
            self._opened = False

    def send_command(self, command: int) -> None:
        self._ensure_opened()
        self._backend.xfer2([command], self.settings.max_speed_hz, 0)

    def read_block(self, length: int) -> bytes:
        self._ensure_opened()
        dummy = [0] * max(length, 1)
        data = self._backend.xfer2(dummy, self.settings.max_speed_hz, 0)
        return bytes(data)

    def _ensure_opened(self) -> None:
        if not self._opened:
            raise RuntimeError("SPI bridge not opened")


class MockSpiBackend:
    def __init__(self, response: Optional[bytes] = None) -> None:
        self.open_calls = 0
        self.response = response or b""
        self.history: list[list[int]] = []

    def open(self, bus: int, device: int) -> None:  # pragma: no cover - simple stub
        self.open_calls += 1

    def close(self) -> None:  # pragma: no cover - simple stub
        pass

    def xfer2(self, data: list[int], speed_hz: int, delay_usec: int) -> list[int]:
        self.history.append(list(data))
        if not self.response:
            return [0 for _ in data]
        return list(self.response[: len(data)])
