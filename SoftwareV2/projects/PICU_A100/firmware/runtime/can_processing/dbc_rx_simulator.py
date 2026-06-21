from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Callable, Mapping, Optional

from .message_lookup import CanMessageLookup, build_message_lookup
from .signal_encoder import build_message_frame


@dataclass
class _SignalModeState:
    signal: str
    mode: str
    config: dict[str, object]
    current: float = 0.0


@dataclass
class _MessageSimState:
    network: str
    message: str
    period_ms: int
    signals: list[_SignalModeState]
    next_due_s: float = 0.0


class DbcRxSimulator:
    def __init__(
        self,
        signal_catalog: Mapping[str, object],
        can_config: Mapping[str, object],
        *,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self.signal_catalog = signal_catalog
        self.can_config = can_config
        self.lookup: CanMessageLookup = build_message_lookup(signal_catalog)
        can_root = can_config.get("can") or {}
        sim_cfg = can_root.get("simulation") or {}
        self.enabled = bool(sim_cfg.get("enabled", False))
        self.profile = str(sim_cfg.get("profile", "dbc_rx_sim"))
        self.default_period_ms = max(1, int(sim_cfg.get("default_period_ms", 100)))
        self.clock = clock or time.monotonic
        self._rng = random.Random(int(sim_cfg.get("random_seed", 1234)))
        self._message_states = self._build_states(sim_cfg)
        self.frames_generated = 0
        self.last_generated_time = 0.0
        self.last_error = ""

    def step(self, now_s: Optional[float] = None) -> list[object]:
        if not self.enabled:
            return []
        current = float(self.clock() if now_s is None else now_s)
        frames = []
        for state in self._message_states:
            if current < state.next_due_s:
                continue
            message = self.lookup.find_message(state.network, state.message)
            if message is None or not message.rx_observable:
                continue
            try:
                values = {signal.signal: self._next_value(signal) for signal in state.signals}
                frame = build_message_frame(
                    message,
                    values,
                    channel=state.network,
                    direction="simnode_to_bus",
                )
            except Exception as exc:
                self.last_error = str(exc)
                continue
            state.next_due_s = current + (state.period_ms / 1000.0)
            self.frames_generated += 1
            self.last_generated_time = current
            frames.append(frame)
        return frames

    def snapshot(self) -> dict:
        return {
            "simulation_enabled": self.enabled,
            "profile": self.profile,
            "simulated_messages": len(self._message_states),
            "frames_generated": self.frames_generated,
            "last_generated_time": self.last_generated_time,
            "last_error": self.last_error,
        }

    def _build_states(self, sim_cfg: Mapping[str, object]) -> list[_MessageSimState]:
        messages = []
        for entry in sim_cfg.get("messages", []) or []:
            if not isinstance(entry, Mapping):
                continue
            if not bool(entry.get("enabled", True)):
                continue
            network = str(entry.get("network", "can0"))
            message_name = str(entry.get("message", ""))
            signals = []
            for signal_cfg in entry.get("signals", []) or []:
                if not isinstance(signal_cfg, Mapping):
                    continue
                start = float(signal_cfg.get("start", signal_cfg.get("value", signal_cfg.get("min", 0.0)) or 0.0))
                signals.append(
                    _SignalModeState(
                        signal=str(signal_cfg.get("signal", "")),
                        mode=str(signal_cfg.get("mode", "constant")),
                        config=dict(signal_cfg),
                        current=start,
                    )
                )
            messages.append(
                _MessageSimState(
                    network=network,
                    message=message_name,
                    period_ms=max(1, int(entry.get("period_ms", self.default_period_ms))),
                    signals=signals,
                )
            )
        return messages

    def _next_value(self, state: _SignalModeState) -> float:
        mode = state.mode.strip().lower()
        cfg = state.config
        if mode == "constant":
            return float(cfg.get("value", state.current))
        if mode == "counter":
            value = state.current
            state.current = value + float(cfg.get("step", 1.0))
            return value
        if mode == "ramp":
            minimum = float(cfg.get("min", 0.0))
            maximum = float(cfg.get("max", minimum))
            step = float(cfg.get("step", 1.0))
            value = state.current
            next_value = value + step
            if next_value > maximum:
                next_value = minimum
            state.current = next_value
            return value
        if mode == "random":
            minimum = float(cfg.get("min", 0.0))
            maximum = float(cfg.get("max", minimum))
            if maximum < minimum:
                minimum, maximum = maximum, minimum
            return self._rng.uniform(minimum, maximum)
        if mode == "sine":
            minimum = float(cfg.get("min", 0.0))
            maximum = float(cfg.get("max", minimum))
            step = float(cfg.get("step", 0.1))
            phase = state.current
            state.current = phase + step
            midpoint = (minimum + maximum) / 2.0
            amplitude = (maximum - minimum) / 2.0
            import math

            return midpoint + amplitude * math.sin(phase)
        return float(cfg.get("value", state.current))
