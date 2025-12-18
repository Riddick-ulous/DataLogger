from __future__ import annotations

import importlib
import math
import random
from typing import Callable, Dict, Optional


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


def register_param_override(name: str, provider: Callable[[], float]) -> None:
    _PARAM_OVERRIDES[name] = provider


def simulate_synthetic_values(param: dict, sample_index: int) -> float:
    """Generate deterministic synthetic values when no live metrics exist."""
    name = param["name"]
    t = float(sample_index)
    if name == "cpuLoadPercent":
        return 30.0 + 20.0 * math.sin(t / 8)
    if name == "cpuTemperatureC":
        return 50.0 + 5.0 * math.cos(t / 12)
    if name == "memoryUsagePercent":
        return 45.0 + 10.0 * math.sin(t / 20)
    if name == "diskUsagePercent":
        base = 55.0 + 5.0 * math.cos(t / 25)
        return max(0.0, min(100.0, base + random.uniform(-2, 2)))
    if name == "testCounter":
        return float(sample_index)
    if name == "pBrakeFront":
        return max(0.0, min(120.0, 60.0 + 20.0 * math.sin(t / 5) + random.uniform(-5, 5)))
    if name == "pBrakeRear":
        return max(0.0, min(120.0, 40.0 + 15.0 * math.cos(t / 7) + random.uniform(-5, 5)))
    if name == "bLogManual":
        return 1.0 if (sample_index // 30) % 2 == 0 else 0.0
    return float(param.get("default", 0.0))


def resolve_param_value(param: dict, entry: dict, metrics: Dict, sample_index: int) -> float:
    """Pick the actual value for a parameter, preferring metrics over synthetic data."""
    name = param["name"]
    override = _PARAM_OVERRIDES.get(name)
    if override is not None:
        try:
            return float(override())
        except Exception:
            pass
    if name == "testCounter":
        return float(entry["sample_index"])
    if name in metrics:
        try:
            return float(metrics[name])
        except (TypeError, ValueError):
            pass
    return simulate_synthetic_values(param, sample_index)
