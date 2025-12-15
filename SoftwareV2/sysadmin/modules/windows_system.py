"""Windows system metrics module."""
from __future__ import annotations
import platform
from typing import Dict

try:
    import psutil  # type: ignore
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore

from modules.base import Parameter

PARAMETERS = [
    Parameter(1, "cpuLoadPercent", "f32", "%", "rt_loop_10", 10, "system", producer_source="host_windows").to_dict(),
    Parameter(2, "cpuTemperatureC", "f32", "degC", "rt_loop_10", 10, "system", producer_source="host_windows").to_dict(),
    Parameter(3, "memoryUsagePercent", "f32", "%", "rt_loop_5", 5, "system", producer_source="host_windows").to_dict(),
    Parameter(4, "diskUsagePercent", "f32", "%", "rt_loop_5", 5, "system", producer_source="host_windows").to_dict(),
    Parameter(5, "testCounter", "f32", "count", "rt_loop_1", 1, "diagnostics", producer_source="host_windows").to_dict(),
    Parameter(1001, "cpuLoadPercentGain", "f32", "", "rt_loop_1", 1, "calibration", writable=True, loggable=False, producer_source="host_windows", default=1.0).to_dict(),
    Parameter(1002, "cpuLoadPercentOffset", "f32", "%", "rt_loop_1", 1, "calibration", writable=True, loggable=False, producer_source="host_windows", default=0.0).to_dict(),
    Parameter(1003, "cpuTemperatureCGain", "f32", "", "rt_loop_1", 1, "calibration", writable=True, loggable=False, producer_source="host_windows", default=1.0).to_dict(),
    Parameter(1004, "cpuTemperatureCOffset", "f32", "degC", "rt_loop_1", 1, "calibration", writable=True, loggable=False, producer_source="host_windows", default=0.0).to_dict(),
    Parameter(1005, "memoryUsagePercentGain", "f32", "", "rt_loop_1", 1, "calibration", writable=True, loggable=False, producer_source="host_windows", default=1.0).to_dict(),
    Parameter(1006, "memoryUsagePercentOffset", "f32", "%", "rt_loop_1", 1, "calibration", writable=True, loggable=False, producer_source="host_windows", default=0.0).to_dict(),
    Parameter(1007, "diskUsagePercentGain", "f32", "", "rt_loop_1", 1, "calibration", writable=True, loggable=False, producer_source="host_windows", default=1.0).to_dict(),
    Parameter(1008, "diskUsagePercentOffset", "f32", "%", "rt_loop_1", 1, "calibration", writable=True, loggable=False, producer_source="host_windows", default=0.0).to_dict(),
]


def collect_metrics() -> Dict[str, float]:
    """Collect live metrics using psutil when available."""
    if psutil is None:
        raise RuntimeError(
            "psutil is required for windows_system.collect_metrics(). "
            "Install via 'pip install psutil'."
        )
    metrics: Dict[str, float] = {}
    metrics["cpuLoadPercent"] = float(psutil.cpu_percent(interval=0))
    temps = psutil.sensors_temperatures() if hasattr(psutil, "sensors_temperatures") else {}
    cpu_temp = None
    for entry in temps.values():
        if entry:
            cpu_temp = entry[0].current
            break
    metrics["cpuTemperatureC"] = float(cpu_temp if cpu_temp is not None else 0.0)
    metrics["memoryUsagePercent"] = float(psutil.virtual_memory().percent)
    disk = psutil.disk_usage("/") if platform.system() != "Windows" else psutil.disk_usage("C:/")
    metrics["diskUsagePercent"] = float(disk.percent)
    metrics["testCounter"] = 0.0
    return metrics
