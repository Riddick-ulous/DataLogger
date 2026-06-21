from __future__ import annotations

import importlib
import json
import math
import random
import time
from pathlib import Path
from typing import Callable, Dict, Optional

import simple_toml  # type: ignore


class MetricsSampler:
    """Wrapper around optional psutil-based metric collectors."""

    def __init__(self, collect_fn: Optional[Callable[[], Dict]]):
        self.collect_fn = collect_fn
        self.failed = False

    def sample(self) -> Dict:
        if self.collect_fn is None:
            return {}
        try:
            return self.collect_fn()
        except Exception as exc:  # pragma: no cover
            if not self.failed:
                print(f"[warn] metrics provider failed: {exc}")
            self.failed = True
            self.collect_fn = None
            return {}


def resolve_metrics_provider(source: str, module_name: str) -> Optional[MetricsSampler]:
    """Return a sampler for psutil-based metrics (or None for synthetic fallback)."""
    if source == "synthetic":
        return None
    if source == "windows":
        module_path = module_name or "modules.windows_system"
    else:  # auto
        module_path = module_name or "modules.windows_system"
    try:
        module = importlib.import_module(module_path)
    except Exception as exc:
        if source != "auto":
            print(f"[warn] failed to import metrics module {module_path}: {exc}")
        return None
    collect_fn = getattr(module, "collect_metrics", None)
    if collect_fn is None:
        if source != "auto":
            print(f"[warn] module {module_path} does not define collect_metrics()")
        return None
    return MetricsSampler(collect_fn)


_PARAM_OVERRIDES: Dict[str, Callable[[], float]] = {}
_TELEMETRY_STATE_FILE: Optional[Path] = None
_TELEMETRY_STATE_CACHE: Dict[str, float] = {}
_TELEMETRY_STATE_TS: float = 0.0
_TELEMETRY_STATE_MTIME: float = 0.0
_TELEMETRY_STATE_TTL_S: float = 0.05
_CAN_STATE_FILE: Optional[Path] = None
_CAN_STATE_CACHE: Dict[str, dict] = {}
_CAN_STATE_META: Dict[str, object] = {}
_CAN_STATE_TS: float = 0.0
_CAN_STATE_MTIME: float = 0.0
_CAN_STATE_TTL_S: float = 0.05
_DEFAULT_SYNTHETIC_SIGNALS: Dict[str, dict] = {
    "cpuLoadPercent": {"mode": "sin", "offset": 30.0, "amplitude": 20.0, "divisor": 8.0},
    "cpuTemperatureC": {"mode": "cos", "offset": 50.0, "amplitude": 5.0, "divisor": 12.0},
    "memoryUsagePercent": {"mode": "sin", "offset": 45.0, "amplitude": 10.0, "divisor": 20.0},
    "diskUsagePercent": {
        "mode": "cos",
        "offset": 55.0,
        "amplitude": 5.0,
        "divisor": 25.0,
        "noise": 2.0,
        "clamp_min": 0.0,
        "clamp_max": 100.0,
    },
    "testCounter": {"mode": "counter", "step": 1.0},
    "bLogManual": {"mode": "toggle", "period": 30, "high": 1.0, "low": 0.0},
}
_SYNTHETIC_SIGNALS: Dict[str, dict] = dict(_DEFAULT_SYNTHETIC_SIGNALS)


def register_param_override(name: str, provider: Callable[[], float]) -> None:
    _PARAM_OVERRIDES[name] = provider


def configure_telemetry_state_file(path: Optional[Path | str]) -> None:
    global _TELEMETRY_STATE_FILE, _TELEMETRY_STATE_CACHE, _TELEMETRY_STATE_TS, _TELEMETRY_STATE_MTIME
    _TELEMETRY_STATE_FILE = Path(path) if path else None
    _TELEMETRY_STATE_CACHE = {}
    _TELEMETRY_STATE_TS = 0.0
    _TELEMETRY_STATE_MTIME = 0.0


def configure_state_override_file(path: Optional[Path | str]) -> None:
    configure_telemetry_state_file(path)


def configure_can_state_file(path: Optional[Path | str]) -> None:
    global _CAN_STATE_FILE, _CAN_STATE_CACHE, _CAN_STATE_META, _CAN_STATE_TS, _CAN_STATE_MTIME
    _CAN_STATE_FILE = Path(path) if path else None
    _CAN_STATE_CACHE = {}
    _CAN_STATE_META = {}
    _CAN_STATE_TS = 0.0
    _CAN_STATE_MTIME = 0.0


def _load_telemetry_values() -> Dict[str, float]:
    global _TELEMETRY_STATE_CACHE, _TELEMETRY_STATE_TS, _TELEMETRY_STATE_MTIME
    if _TELEMETRY_STATE_FILE is None:
        return {}
    now = time.monotonic()
    if _TELEMETRY_STATE_CACHE and (now - _TELEMETRY_STATE_TS) < _TELEMETRY_STATE_TTL_S:
        return dict(_TELEMETRY_STATE_CACHE)
    try:
        mtime = _TELEMETRY_STATE_FILE.stat().st_mtime
    except OSError:
        _TELEMETRY_STATE_CACHE = {}
        _TELEMETRY_STATE_TS = now
        _TELEMETRY_STATE_MTIME = 0.0
        return {}
    if _TELEMETRY_STATE_CACHE and mtime == _TELEMETRY_STATE_MTIME:
        _TELEMETRY_STATE_TS = now
        return dict(_TELEMETRY_STATE_CACHE)
    try:
        payload = json.loads(_TELEMETRY_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        _TELEMETRY_STATE_CACHE = {}
        _TELEMETRY_STATE_TS = now
        _TELEMETRY_STATE_MTIME = mtime
        return {}
    values = {}
    for name, value in (payload.get("parameters") or {}).items():
        try:
            values[str(name)] = float(value)
        except (TypeError, ValueError):
            continue
    _TELEMETRY_STATE_CACHE = values
    _TELEMETRY_STATE_TS = now
    _TELEMETRY_STATE_MTIME = mtime
    return dict(values)


def _load_can_state() -> Dict[str, dict]:
    global _CAN_STATE_CACHE, _CAN_STATE_META, _CAN_STATE_TS, _CAN_STATE_MTIME
    if _CAN_STATE_FILE is None:
        return {}
    now = time.monotonic()
    if _CAN_STATE_CACHE and (now - _CAN_STATE_TS) < _CAN_STATE_TTL_S:
        return dict(_CAN_STATE_CACHE)
    try:
        mtime = _CAN_STATE_FILE.stat().st_mtime
    except OSError:
        _CAN_STATE_CACHE = {}
        _CAN_STATE_META = {}
        _CAN_STATE_TS = now
        _CAN_STATE_MTIME = 0.0
        return {}
    if _CAN_STATE_CACHE and mtime == _CAN_STATE_MTIME:
        _CAN_STATE_TS = now
        return dict(_CAN_STATE_CACHE)
    try:
        payload = json.loads(_CAN_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        _CAN_STATE_CACHE = {}
        _CAN_STATE_META = {}
        _CAN_STATE_TS = now
        _CAN_STATE_MTIME = mtime
        return {}
    values = {}
    for name, value in (payload.get("parameters") or {}).items():
        if isinstance(value, dict):
            values[str(name)] = value
    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    _CAN_STATE_CACHE = values
    _CAN_STATE_META = dict(meta)
    _CAN_STATE_TS = now
    _CAN_STATE_MTIME = mtime
    return dict(values)


def get_can_parameter_state(name: str) -> Optional[dict]:
    state = _load_can_state().get(name)
    if state is None:
        return None
    return _apply_can_state_policy(state)


def _apply_can_state_policy(state: dict) -> dict:
    clone = dict(state)
    now = time.time()
    try:
        last_update = float(clone.get("last_update", 0.0) or 0.0)
    except (TypeError, ValueError):
        last_update = 0.0
    age_ms = max(0, int((now - last_update) * 1000)) if last_update > 0 else 0
    clone["age_ms"] = age_ms
    timeout_raw = clone.get("timeout_ms")
    if timeout_raw is None:
        timeout_raw = _CAN_STATE_META.get("default_timeout_ms", 500)
    try:
        timeout_ms = int(timeout_raw)
    except (TypeError, ValueError):
        timeout_ms = 500
    missing_policy = str(_CAN_STATE_META.get("missing_value_policy", "mark_invalid"))
    invalid_policy = str(_CAN_STATE_META.get("invalid_value_policy", "mark_invalid"))
    default_value = clone.get("default_value")
    if timeout_ms > 0 and age_ms > timeout_ms:
        if missing_policy == "keep_last":
            clone["quality"] = "stale"
            clone["valid"] = True
        elif missing_policy == "default_value" and default_value is not None:
            clone["value"] = default_value
            clone["quality"] = "default_value"
            clone["valid"] = True
        else:
            clone["quality"] = "timeout"
            clone["valid"] = False
    elif not bool(clone.get("valid", False)) and invalid_policy == "keep_last" and clone.get("value") is not None:
        clone["quality"] = "stale"
        clone["valid"] = True
    return clone


def configure_synthetic_signals(path: Optional[Path | str]) -> None:
    """Load project-provided synthetic signal definitions."""
    global _SYNTHETIC_SIGNALS
    _SYNTHETIC_SIGNALS = dict(_DEFAULT_SYNTHETIC_SIGNALS)
    if path is None:
        return
    candidate = Path(path)
    if not candidate.exists():
        return
    try:
        data = simple_toml.load(candidate)
    except Exception as exc:  # pragma: no cover - config errors bubble as warnings
        print(f"[warn] failed to read synthetic signals {candidate}: {exc}")
        return
    signals = []
    if "signals" in data:
        signals = data.get("signals", [])
    elif "synthetic" in data:
        signals = data["synthetic"].get("signals", [])
    for entry in signals:
        name = entry.get("name")
        if not name:
            continue
        _SYNTHETIC_SIGNALS[name] = entry


def _apply_profile(profile: dict, sample_index: int, *, rng: Optional[random.Random] = None) -> float:
    mode = (profile.get("mode") or "sin").lower()
    offset = float(profile.get("offset", 0.0))
    amplitude = float(profile.get("amplitude", 0.0))
    divisor = float(profile.get("divisor", 1.0))
    divisor = divisor if divisor > 0 else 1.0
    noise = float(profile.get("noise", 0.0))
    clamp_min = profile.get("clamp_min")
    clamp_max = profile.get("clamp_max")

    if mode == "counter":
        step = float(profile.get("step", 1.0))
        value = offset + sample_index * step
    elif mode == "toggle":
        period = int(profile.get("period", 1))
        period = period if period > 0 else 1
        high = float(profile.get("high", 1.0))
        low = float(profile.get("low", 0.0))
        state = 0 if ((sample_index // period) % 2 == 0) else 1
        value = high if state == 0 else low
    else:
        angle = sample_index / divisor
        if mode == "cos":
            base = math.cos(angle)
        else:
            base = math.sin(angle)
        value = offset + amplitude * base

    if noise > 0:
        noise_rng = rng or random
        value += noise_rng.uniform(-noise, noise)
    if clamp_min is not None:
        value = max(float(clamp_min), value)
    if clamp_max is not None:
        value = min(float(clamp_max), value)
    return value


def simulate_synthetic_values(param: dict, sample_index: int, *, rng: Optional[random.Random] = None) -> float:
    """Generate deterministic synthetic values when no live metrics exist."""
    name = param["name"]
    profile = _SYNTHETIC_SIGNALS.get(name)
    if profile:
        try:
            return _apply_profile(profile, sample_index, rng=rng)
        except Exception:
            pass
    if name == "testCounter":
        return float(sample_index)
    return float(param.get("default", 0.0))


def resolve_param_value(
    param: dict,
    entry: dict,
    metrics: Dict,
    sample_index: int,
    *,
    rng: Optional[random.Random] = None,
) -> float:
    """Resolve a parameter value from its declared producer source."""
    name = param["name"]
    producer_source = str(param.get("producer_source", "")).lower()
    override = _PARAM_OVERRIDES.get(name)
    if override is not None:
        try:
            return float(override())
        except Exception:
            pass
    if producer_source.startswith("stm32"):
        if producer_source == "stm32_can":
            can_state = get_can_parameter_state(name)
            if can_state is not None and can_state.get("value") is not None and bool(can_state.get("valid", False)):
                try:
                    return float(can_state["value"])
                except (TypeError, ValueError):
                    return float(param.get("default", 0.0))
        telemetry_values = _load_telemetry_values()
        if name in telemetry_values:
            return float(telemetry_values[name])
        return float(param.get("default", 0.0))
    if name == "testCounter":
        return float(entry["sample_index"])
    if name in metrics:
        try:
            return float(metrics[name])
        except (TypeError, ValueError):
            pass
    return simulate_synthetic_values(param, sample_index, rng=rng)
