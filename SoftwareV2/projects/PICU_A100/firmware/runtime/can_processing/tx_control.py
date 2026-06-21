from __future__ import annotations

import threading
import time
from typing import Any, Callable, Mapping, Optional

from .message_lookup import CanMessageLookup, build_message_lookup
from .tx_message_state import CanTxMessageState, CanTxStateError


class CanTxControlError(RuntimeError):
    """Raised when a CAN TX signal update is not allowed or can not be sent."""


class CanTxControl:
    def __init__(
        self,
        send_frame: Callable[[object], Mapping[str, Any]],
        signal_catalog: Mapping[str, object],
        can_config: Mapping[str, object],
        *,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self.send_frame = send_frame
        self.signal_catalog = signal_catalog
        self.can_config = can_config
        self.lookup: CanMessageLookup = build_message_lookup(signal_catalog)
        can_root = can_config.get("can") or {}
        self.tx_enable = list(can_root.get("tx_enable", []) or [])
        self.tx_defaults = list(can_root.get("tx_defaults", []) or [])
        self.state = CanTxMessageState(self.lookup, self.tx_defaults)
        self.clock = clock or time.monotonic
        self._lock = threading.RLock()
        self._last_sent: dict[tuple[str, str, str], float] = {}

    def set_can_signal(self, network: str, message_name: str, signal_name: str, value: float) -> dict[str, Any]:
        message = self.lookup.find_message(network, message_name)
        if message is None:
            raise CanTxControlError(f"unknown CAN message {network}/{message_name}")
        if not message.tx_capable:
            raise CanTxControlError(f"message {network}/{message_name} is not tx_capable")
        signal = self.lookup.find_signal(network, message_name, signal_name)
        if signal is None:
            raise CanTxControlError(f"unknown CAN signal {network}/{message_name}/{signal_name}")
        rule = self._find_tx_rule(network, message_name, signal_name)
        if rule is None or not bool(rule.get("enabled", False)):
            raise CanTxControlError(f"signal {network}/{message_name}/{signal_name} is not enabled for TX")
        self._validate_value(signal, float(value))
        now = float(self.clock())
        self._check_rate_limit(network, message_name, signal_name, rule, now)
        with self._lock:
            self.state.set_signal(network, message_name, signal_name, float(value))
            try:
                frame = self.state.build_frame(network, message_name)
            except CanTxStateError as exc:
                raise CanTxControlError(str(exc)) from exc
        try:
            result = self.send_frame(frame)
        except Exception as exc:
            raise CanTxControlError(str(exc)) from exc
        with self._lock:
            self._last_sent[(network, message_name, signal_name)] = now
        return {
            "ok": True,
            "network": network,
            "message": message_name,
            "signal": signal_name,
            "value": float(value),
            "can_id": frame.can_id,
            "fd_format": frame.fd_format,
            "extended": frame.extended,
            "data_hex": frame.data.hex(),
            "tx_allowed": True,
            "tx_rejected": False,
            "confirm_write": bool(rule.get("confirm_write", False)),
            "timestamp": now,
            "result": dict(result),
        }

    def _find_tx_rule(self, network: str, message_name: str, signal_name: str) -> Optional[Mapping[str, object]]:
        for entry in self.tx_enable:
            if not isinstance(entry, Mapping):
                continue
            if str(entry.get("network", network) or network) != network:
                continue
            if str(entry.get("message", "")) != message_name:
                continue
            if str(entry.get("signal", "")) != signal_name:
                continue
            return entry
        return None

    def _check_rate_limit(
        self,
        network: str,
        message_name: str,
        signal_name: str,
        rule: Mapping[str, object],
        now: float,
    ) -> None:
        rate_limit_hz = float(rule.get("rate_limit_hz", 0.0) or 0.0)
        if rate_limit_hz <= 0:
            return
        min_interval = 1.0 / rate_limit_hz
        last = self._last_sent.get((network, message_name, signal_name))
        if last is not None and (now - last) < min_interval:
            raise CanTxControlError(f"rate limit active for {network}/{message_name}/{signal_name}")

    def _validate_value(self, signal, value: float) -> None:
        if signal.minimum is not None and value < signal.minimum:
            raise CanTxControlError(f"value below minimum for {signal.signal}")
        if signal.maximum is not None and value > signal.maximum:
            raise CanTxControlError(f"value above maximum for {signal.signal}")
        if signal.choices:
            if int(round(value)) not in signal.choices:
                raise CanTxControlError(f"value not allowed by choices for {signal.signal}")
