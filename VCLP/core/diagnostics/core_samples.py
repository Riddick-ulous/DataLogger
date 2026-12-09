"""Materialize the admitted periodic Core profile from authoritative samples."""
from dataclasses import dataclass

from core.diagnostics.profiles import logging_plan


@dataclass(frozen=True)
class Sample:
    name: str
    uuid: str
    kind: str
    unit: str
    value: int | bytes
    source_ns: int
    quality: int


def core_samples(observations, sample_ns):
    """Apply Core age rules. A missing producer never yields a valid zero."""
    result = []
    for channel in logging_plan([])["system_core"]["periodic"]:
        name = channel["name"]
        kind = channel["type"]["kind"]
        value, source_ns = observations.get(name, (None, 0))
        if value is None:
            value = bytes(16) if kind == "array" else 0
            quality = 0
        elif source_ns < 0 or source_ns > sample_ns:
            raise ValueError(f"{name}: source outside sample clock")
        else:
            quality = 1 | (2 if sample_ns - source_ns > channel["stale_after_ns"] else 0)
        result.append(Sample(name, channel["uuid"], kind, channel["unit"], value,
                             source_ns, quality))
    return result
