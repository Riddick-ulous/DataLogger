"""Windows system metrics module."""
from __future__ import annotations
import platform
from typing import Dict, Optional

try:
    import psutil  # type: ignore
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore

try:
    import wmi  # type: ignore
except ImportError:  # pragma: no cover
    wmi = None  # type: ignore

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
    Parameter(1100, "bLogManual", "f32", "", "rt_loop_1", 1, "control", producer_source="runtime_control", loggable=True, default=0.0).to_dict(),
    Parameter(1101, "logState", "f32", "", "rt_loop_1", 1, "control", producer_source="runtime_control", loggable=True, default=0.0).to_dict(),
]


def _read_cpu_temp_psutil() -> Optional[float]:
    if psutil is None or not hasattr(psutil, "sensors_temperatures"):  # pragma: no cover
        return None
    temps = psutil.sensors_temperatures()
    for entry in temps.values():
        if entry:
            return float(entry[0].current)
    return None


def _read_cpu_temp_wmi() -> Optional[float]:
    if wmi is None or platform.system() != "Windows":  # pragma: no cover
        return None
    try:
        sensor = wmi.WMI(namespace="root\\WMI")
        readings = sensor.MSAcpi_ThermalZoneTemperature()
        for item in readings:
            # value reported in tenths of Kelvin
            return float(item.CurrentTemperature / 10.0 - 273.15)
    except Exception:
        return None
    return None


def collect_metrics() -> Dict[str, float]:
    """Collect live metrics using psutil/WMI when available."""
    if psutil is None:  # pragma: no cover
        raise RuntimeError(
            "psutil is required for windows_system.collect_metrics(). "
            "Install via 'pip install psutil'."
        )
    metrics: Dict[str, float] = {}
    metrics["cpuLoadPercent"] = float(psutil.cpu_percent(interval=0))
    cpu_temp = _read_cpu_temp_psutil()
    if cpu_temp is None:
        cpu_temp = _read_cpu_temp_wmi()
    metrics["cpuTemperatureC"] = float(cpu_temp if cpu_temp is not None else 0.0)
    metrics["memoryUsagePercent"] = float(psutil.virtual_memory().percent)
    disk = psutil.disk_usage("/") if platform.system() != "Windows" else psutil.disk_usage("C:/")
    metrics["diskUsagePercent"] = float(disk.percent)
    metrics["testCounter"] = 0.0
    return metrics
