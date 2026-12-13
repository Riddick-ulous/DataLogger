"""Bounded host plant stepping contract for a future FMI adapter."""
from dataclasses import dataclass
from math import isfinite
import re


@dataclass(frozen=True)
class Port:
    name: str
    unit: str


@dataclass(frozen=True)
class PlantProfile:
    inputs: tuple[Port, ...]
    outputs: tuple[Port, ...]
    step_ns: int
    parameter_sha256: str

    def __post_init__(self):
        if (type(self.step_ns) is not int or not 1 <= self.step_ns <= 10**9
                or not isinstance(self.parameter_sha256, str)
                or not re.fullmatch(r'[0-9a-f]{64}', self.parameter_sha256)):
            raise ValueError('Invalid plant time step or parameter identity')
        for ports in (self.inputs, self.outputs):
            if (not isinstance(ports, tuple) or len(ports) > 256 or any(
                not isinstance(port, Port) or not isinstance(port.name, str) or not port.name
                or not isinstance(port.unit, str) or not port.unit for port in ports
            ) or len({port.name for port in ports}) != len(ports)):
                raise ValueError('Invalid bounded plant port declarations')


class PlantStepper:
    """One plant owner. Times and values cross the adapter only at step boundaries."""

    def __init__(self, profile, backend, *, start_ns=0):
        if type(start_ns) is not int or not 0 <= start_ns < 2**64 or not callable(backend):
            raise ValueError('Invalid plant owner or initial time')
        self.profile, self._backend = profile, backend
        self.now_ns, self.failed = start_ns, False

    @staticmethod
    def _values(ports, values):
        if not isinstance(values, dict) or set(values) != {port.name for port in ports}:
            raise ValueError('Plant ports do not match the admitted profile')
        result = {}
        for port in ports:
            unit, value = values[port.name]
            if (unit != port.unit or type(value) not in (int, float)
                    or (type(value) is int and value.bit_length() > 53) or not isfinite(value)):
                raise ValueError(f'Plant value outside admitted unit or type: {port.name}')
            result[port.name] = (unit, value)
        return result

    def step(self, through_ns, parameter_sha256, inputs):
        if self.failed:
            raise RuntimeError('Plant must be restarted after a failed backend step')
        if (type(through_ns) is not int or through_ns >= 2**64
                or through_ns != self.now_ns + self.profile.step_ns
                or parameter_sha256 != self.profile.parameter_sha256):
            raise ValueError('Unexpected plant logical time or parameter identity')
        values = self._values(self.profile.inputs, inputs)
        try:
            output = self._values(self.profile.outputs,
                                  self._backend(self.now_ns, through_ns, parameter_sha256, values))
        except Exception:
            self.failed = True
            raise
        self.now_ns = through_ns
        return output
