"""ICD-06 affine mapping for a single local monotonic clock owner."""
from dataclasses import dataclass

from core.time.status import TimeStatus


@dataclass(frozen=True)
class AffineMapping:
    status: TimeStatus
    local_tick0: int
    domain_ns0: int
    rate_ppb: int

    def __post_init__(self):
        if (type(self.local_tick0) is not int or self.local_tick0 < 0
                or type(self.domain_ns0) is not int or self.domain_ns0 < 0
                or type(self.rate_ppb) is not int or self.rate_ppb <= -1_000_000_000):
            raise ValueError("invalid affine clock mapping")

    def domain_ns(self, tick):
        if type(tick) is not int or tick < self.local_tick0:
            raise ValueError("tick precedes mapping anchor")
        return self.domain_ns0 + (tick - self.local_tick0) * (
            1_000_000_000 + self.rate_ppb) // 1_000_000_000


class ClockMapping:
    """Replace future mapping segments while retaining past conversion evidence."""
    def __init__(self, initial):
        self.segments = [initial]
        self.observed_tick = None

    def install(self, mapping):
        previous = self.segments[-1]
        earlier, later = previous.status, mapping.status
        if earlier.domain != later.domain:
            raise ValueError("new domain requires a separate mapping history")
        if (mapping.local_tick0 <= previous.local_tick0 or later.term < earlier.term
                or later.epoch < earlier.epoch):
            raise ValueError("obsolete clock mapping")
        if ((later.master, later.term) != (earlier.master, earlier.term)
                and later.epoch <= earlier.epoch):
            raise ValueError("master change requires a new epoch")
        if self.observed_tick is not None and mapping.local_tick0 <= self.observed_tick:
            raise ValueError("clock mapping would change a converted tick")
        if mapping.domain_ns0 < previous.domain_ns(mapping.local_tick0):
            raise ValueError("clock mapping would step backwards")
        self.segments.append(mapping)

    def convert(self, tick):
        for mapping in reversed(self.segments):
            if tick >= mapping.local_tick0:
                value = mapping.domain_ns(tick)
                if self.observed_tick is None or tick > self.observed_tick:
                    self.observed_tick = tick
                return value, mapping.status
        raise LookupError("clock tick has no mapping")
