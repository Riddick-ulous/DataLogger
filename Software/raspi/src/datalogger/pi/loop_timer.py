from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, Optional


TimeProvider = Callable[[], int]
LoopCallback = Callable[[], None]


@dataclass
class LoopTimerMetrics:
    period_ms: int
    usage_permille: int = 0
    max_current_permille: int = 0
    max_previous_permille: int = 0
    last_start_ns: int = 0
    last_exec_time_ns: int = 0


class LoopTimer:
    """Lightweight scheduler helper analogous to the STM loop timer."""

    def __init__(self, period_ms: int, *, parent: "LoopTimer | None" = None) -> None:
        if period_ms <= 0:
            raise ValueError("period_ms must be positive")
        self.period_ms = period_ms
        self.parent = parent
        self.last_tick_ms = -period_ms
        self.metrics = LoopTimerMetrics(period_ms=period_ms)
        self._start_ns: int = 0

    def due(self, current_tick_ms: int) -> bool:
        if self.parent and self.parent.last_tick_ms == self.last_tick_ms:
            return False
        return (current_tick_ms - self.last_tick_ms) >= self.period_ms

    def start(self, current_tick_ms: int, start_ns: int) -> None:
        self.last_tick_ms = current_tick_ms
        self._start_ns = start_ns
        self.metrics.last_start_ns = start_ns
        self.metrics.max_previous_permille = self.metrics.max_current_permille
        self.metrics.max_current_permille = 0

    def end(self, end_ns: int) -> None:
        exec_time_ns = end_ns - self._start_ns
        if exec_time_ns < 0:
            exec_time_ns = 0
        self.metrics.last_exec_time_ns = exec_time_ns
        denom_ns = self.period_ms * 1_000_000
        usage = int(min(1000, (exec_time_ns * 1000) / denom_ns)) if denom_ns > 0 else 0
        self.metrics.usage_permille = usage
        if usage > self.metrics.max_current_permille:
            self.metrics.max_current_permille = usage


class LoopEntry:
    def __init__(self, name: str, timer: LoopTimer, callback: LoopCallback) -> None:
        self.name = name
        self.timer = timer
        self.callback = callback


class LoopManager:
    """Scheduler for Raspberry Pi loops mirroring the STM multitier structure."""

    def __init__(self, *, time_provider: Optional[TimeProvider] = None) -> None:
        self._time_provider = time_provider or time.monotonic_ns
        self._entries: Dict[str, LoopEntry] = {}

    def register(
        self,
        name: str,
        period_ms: int,
        callback: LoopCallback,
        *,
        parent: Optional[str] = None,
    ) -> None:
        if name in self._entries:
            raise ValueError(f"loop '{name}' already registered")
        parent_timer: LoopTimer | None = None
        if parent is not None:
            try:
                parent_timer = self._entries[parent].timer
            except KeyError as exc:
                raise KeyError(f"parent loop '{parent}' not registered") from exc
        timer = LoopTimer(period_ms, parent=parent_timer)
        self._entries[name] = LoopEntry(name, timer, callback)

    def unregister(self, name: str) -> None:
        self._entries.pop(name, None)

    def run_pending(self) -> None:
        now_ns = self._time_provider()
        current_tick_ms = now_ns // 1_000_000
        for entry in sorted(self._entries.values(), key=lambda e: e.timer.period_ms):
            timer = entry.timer
            if timer.due(current_tick_ms):
                timer.start(current_tick_ms, now_ns)
                try:
                    entry.callback()
                finally:
                    end_ns = self._time_provider()
                    timer.end(end_ns)

    def get_metrics(self, name: str) -> LoopTimerMetrics:
        try:
            return self._entries[name].timer.metrics
        except KeyError as exc:
            raise KeyError(f"loop '{name}' not registered") from exc

    def iter_metrics(self) -> Iterable[LoopTimerMetrics]:
        for entry in self._entries.values():
            yield entry.timer.metrics
