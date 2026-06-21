from __future__ import annotations

import threading
from typing import Mapping, Optional

from spi_comm.can_types import CanFrame

from .message_lookup import CanMessageLookup
from .signal_encoder import CanSignalEncodeError, build_message_frame


class CanTxStateError(ValueError):
    """Raised when a TX message can not be built from the current state."""


class CanTxMessageState:
    def __init__(
        self,
        lookup: CanMessageLookup,
        tx_defaults: list[Mapping[str, object]] | None = None,
    ) -> None:
        self.lookup = lookup
        self.tx_defaults = list(tx_defaults or [])
        self._lock = threading.RLock()
        self._message_values: dict[tuple[str, str], dict[str, float]] = {}

    def set_signal(self, network: str, message_name: str, signal_name: str, value: float) -> None:
        key = (str(network), str(message_name))
        with self._lock:
            self._message_values.setdefault(key, {})[str(signal_name)] = float(value)

    def get_signal_values(self, network: str, message_name: str) -> dict[str, float]:
        key = (str(network), str(message_name))
        with self._lock:
            return dict(self._message_values.get(key, {}))

    def build_frame(self, network: str, message_name: str) -> CanFrame:
        message = self.lookup.find_message(network, message_name)
        if message is None:
            raise CanTxStateError(f"unknown CAN message {network}/{message_name}")
        key = (str(network), str(message_name))
        with self._lock:
            current = dict(self._message_values.get(key, {}))
        merged: dict[str, float] = {}
        for signal in message.signals:
            default = self._resolve_default_value(message.network, message.name, signal.signal)
            if default is not None:
                merged[signal.signal] = float(default)
            elif signal.default_value is not None:
                merged[signal.signal] = float(signal.default_value)
        merged.update(current)
        missing = [signal.signal for signal in message.signals if signal.signal not in merged]
        if missing:
            raise CanTxStateError(f"missing defaults for signals: {', '.join(missing)}")
        try:
            frame = build_message_frame(
                message,
                merged,
                channel=message.network,
                direction="rpi_to_stm",
            )
        except CanSignalEncodeError as exc:
            raise CanTxStateError(str(exc)) from exc
        with self._lock:
            self._message_values[key] = dict(merged)
        return frame

    def _resolve_default_value(self, network: str, message: str, signal: str) -> Optional[float]:
        for entry in self.tx_defaults:
            if str(entry.get("message", "")) != message:
                continue
            entry_network = str(entry.get("network", network) or network)
            if entry_network != network:
                continue
            if str(entry.get("signal", "")) != signal:
                continue
            if entry.get("value") is None:
                return None
            return float(entry.get("value"))
        return None
