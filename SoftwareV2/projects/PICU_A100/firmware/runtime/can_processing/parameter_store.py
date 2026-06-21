from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Iterable, Optional

from .models import CanParameterValue, DecodedCanSignal


class CanParameterStore:
    def __init__(
        self,
        *,
        state_path: Optional[Path] = None,
        default_timeout_ms: int = 500,
        missing_value_policy: str = "mark_invalid",
        invalid_value_policy: str = "mark_invalid",
    ) -> None:
        self.state_path = state_path
        self.default_timeout_ms = int(default_timeout_ms)
        self.missing_value_policy = str(missing_value_policy)
        self.invalid_value_policy = str(invalid_value_policy)
        self._lock = threading.RLock()
        self._values: dict[str, CanParameterValue] = {}

    def update(self, decoded: DecodedCanSignal) -> None:
        with self._lock:
            age_ms = 0
            entry = CanParameterValue(
                parameter=decoded.parameter,
                value=decoded.value,
                unit=decoded.unit,
                source=decoded.source,
                valid=decoded.valid,
                quality=decoded.quality,
                last_update=float(decoded.timestamp),
                age_ms=age_ms,
                raw_can_id=decoded.raw_can_id,
                raw_message_name=decoded.raw_message_name,
                raw_signal_name=decoded.raw_signal_name,
                timeout_ms=decoded.timeout_ms,
                decode_error=decoded.decode_error,
                default_value=decoded.default_value,
            )
            self._values[decoded.parameter] = entry
            self._persist_locked()

    def get(self, parameter: str, *, now: Optional[float] = None) -> Optional[CanParameterValue]:
        with self._lock:
            entry = self._values.get(parameter)
            if entry is None:
                return None
            return self._apply_policy(entry, now=now)

    def snapshot(self, *, now: Optional[float] = None) -> dict[str, dict]:
        with self._lock:
            return {
                key: self._apply_policy(value, now=now).to_dict()
                for key, value in self._values.items()
            }

    def clear(self) -> None:
        with self._lock:
            self._values.clear()
            self._persist_locked()

    def get_live_values(self, parameters: Optional[Iterable[str]] = None, *, now: Optional[float] = None) -> dict[str, dict]:
        with self._lock:
            selected = set(parameters or [])
            items = self._values.items() if not selected else ((key, value) for key, value in self._values.items() if key in selected)
            return {key: self._apply_policy(value, now=now).to_dict() for key, value in items}

    def _apply_policy(self, entry: CanParameterValue, *, now: Optional[float] = None) -> CanParameterValue:
        current = float(now if now is not None else time.time())
        age_ms = max(0, int((current - entry.last_update) * 1000))
        timeout_ms = entry.timeout_ms if entry.timeout_ms is not None else self.default_timeout_ms
        clone_payload = entry.to_dict()
        clone_payload["age_ms"] = age_ms
        clone = CanParameterValue(**clone_payload)
        if timeout_ms > 0 and age_ms > timeout_ms:
            if self.missing_value_policy == "keep_last":
                clone.quality = "stale"
                clone.valid = True
            elif self.missing_value_policy == "default_value" and clone.default_value is not None:
                clone.value = clone.default_value
                clone.quality = "default_value"
                clone.valid = True
            else:
                clone.quality = "timeout"
                clone.valid = False
        elif not clone.valid and self.invalid_value_policy == "keep_last" and clone.value is not None:
            clone.quality = "stale"
            clone.valid = True
        return clone

    def _persist_locked(self) -> None:
        if self.state_path is None:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "meta": {
                "default_timeout_ms": self.default_timeout_ms,
                "missing_value_policy": self.missing_value_policy,
                "invalid_value_policy": self.invalid_value_policy,
            },
            "parameters": {
                key: value.to_dict()
                for key, value in self._values.items()
            }
        }
        tmp_path = self.state_path.with_name(f"{self.state_path.name}.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp_path.replace(self.state_path)
