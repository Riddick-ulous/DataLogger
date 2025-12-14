from __future__ import annotations

from pathlib import Path
from typing import Optional

from .loop_timer import LoopManager
from .registry import register_variable_ref

_default_userspace: "UserSpace | None" = None


class _CpuUsageSampler:
    def __init__(self) -> None:
        self._previous_total: Optional[int] = None
        self._previous_idle: Optional[int] = None

    def sample_permille(self) -> int:
        try:
            with open("/proc/stat", "r", encoding="ascii") as handle:
                line = handle.readline()
        except OSError:
            return 0
        if not line.startswith("cpu"):
            return 0
        parts = line.strip().split()
        if len(parts) < 5:
            return 0
        try:
            values = [int(value) for value in parts[1:]]
        except ValueError:
            return 0

        idle = values[3] + (values[4] if len(values) > 4 else 0)
        total = sum(values[:8]) if len(values) >= 8 else sum(values)

        previous_total = self._previous_total
        previous_idle = self._previous_idle
        self._previous_total = total
        self._previous_idle = idle
        if previous_total is None or previous_idle is None:
            return 0

        delta_total = total - previous_total
        delta_idle = idle - previous_idle
        if delta_total <= 0:
            return 0

        busy = delta_total - delta_idle
        if busy < 0:
            busy = 0
        usage = (busy * 1000 + delta_total // 2) // delta_total
        return min(usage, 1000)


class _MemorySampler:
    def sample_available_kib(self) -> Optional[int]:
        try:
            with open("/proc/meminfo", "r", encoding="ascii") as handle:
                for line in handle:
                    if line.startswith("MemAvailable:"):
                        parts = line.split()
                        if len(parts) >= 2:
                            return int(parts[1])
        except (OSError, ValueError):
            return None
        return None


class _CpuTemperatureSampler:
    def __init__(self) -> None:
        self._candidates = [
            Path("/sys/class/thermal/thermal_zone0/temp"),
            Path("/sys/class/hwmon/hwmon0/temp1_input"),
        ]

    def sample_millideg(self) -> Optional[int]:
        for path in self._candidates:
            try:
                text = path.read_text(encoding="ascii").strip()
            except OSError:
                continue
            if not text:
                continue
            try:
                value = int(text)
            except ValueError:
                try:
                    value = int(float(text) * 1000.0)
                except ValueError:
                    continue
            if value < 0:
                continue
            if value < 1000:
                value *= 1000
            return value
        return None


class PiMetricsSampler:
    def __init__(self) -> None:
        self.cpu_load_permille = 0
        self.mem_available_kib = 0
        self.cpu_temp_millideg = 0
        self._cpu = _CpuUsageSampler()
        self._memory = _MemorySampler()
        self._temperature = _CpuTemperatureSampler()

    def update(self) -> None:
        self.cpu_load_permille = self._cpu.sample_permille()
        mem_available = self._memory.sample_available_kib()
        if mem_available is not None:
            self.mem_available_kib = mem_available
        cpu_temp = self._temperature.sample_millideg()
        if cpu_temp is not None:
            self.cpu_temp_millideg = cpu_temp


class UserSpace:
    """Simple userspace example with a 100 Hz loop counter."""

    def __init__(
        self,
        loop_manager: Optional[LoopManager] = None,
        *,
        identifier: str = "pi.userspace.loop_counter",
    ) -> None:
        self.loop_manager = loop_manager or LoopManager()
        self.loop_counter = 0
        self.metrics = PiMetricsSampler()

        register_variable_ref(
            self,
            "loop_counter",
            identifier=identifier,
            description="Userspace 100 Hz loop counter",
            rate_hz=100,
            replace=True,
        )
        register_variable_ref(
            self.metrics,
            "cpu_load_permille",
            identifier="pi.cpu_load",
            numeric_id=0x1000,
            storage_bytes=2,
            rate_hz=100,
            gain=0.1,
            unit="percent",
            description="Instantaneous CPU utilisation in percent.",
            replace=True,
        )
        register_variable_ref(
            self.metrics,
            "mem_available_kib",
            identifier="pi.mem_free",
            numeric_id=0x1001,
            storage_bytes=4,
            rate_hz=10,
            gain=1024.0,
            unit="bytes",
            description="Available memory reported by /proc/meminfo.",
            replace=True,
        )
        register_variable_ref(
            self.metrics,
            "cpu_temp_millideg",
            identifier="pi.cpu.temperature",
            numeric_id=0x1002,
            storage_bytes=4,
            rate_hz=10,
            gain=0.001,
            unit="degC",
            description="CPU temperature in degrees Celsius.",
            replace=True,
        )

        self.loop_manager.register("userspace.loop_100hz", 10, self._loop)

    def _loop(self) -> None:
        self.metrics.update()
        self.loop_counter = (self.loop_counter + 1) & 0xFFFFFFFF

    def tick(self) -> None:
        self.loop_manager.run_pending()


def initialize_default_userspace() -> UserSpace:
    global _default_userspace
    if _default_userspace is None:
        _default_userspace = UserSpace()
    return _default_userspace


def reset_default_userspace_for_tests() -> None:
    global _default_userspace
    _default_userspace = None


__all__ = ["UserSpace", "initialize_default_userspace", "reset_default_userspace_for_tests"]
