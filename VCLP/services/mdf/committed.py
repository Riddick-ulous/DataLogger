"""Host MDF4 sink for committed scalar observations from a bounded capture window."""
from collections import defaultdict
from dataclasses import dataclass

import asammdf
import numpy as np


@dataclass(frozen=True)
class Observation:
    boot: bytes
    node: int
    core: int
    task: int
    domain: int
    release: int
    commit: int
    dispatch_ns: int
    generation: int
    dropped_before: int
    slot: int
    bits: int
    source_ns: int
    source_seq: int
    epoch: int
    quality: int
    type: int


TYPES = {
    1: "u1", 2: "i1", 3: "<u2", 4: "<i2", 5: "<u4", 6: "<i4",
    7: "<u8", 8: "<i8", 9: "<f4", 10: "<f8", 11: "u1", 12: "<i4",
}


def write_committed(path, observations, names):
    """Write one admitted capture window; the caller owns its size limit."""
    grouped = defaultdict(list)
    for row in observations:
        if len(row.boot) != 16 or row.slot not in names or row.type not in TYPES:
            raise ValueError("invalid committed observation")
        grouped[row.slot].append(row)
    with asammdf.MDF(version="4.20") as recording:
        for slot, rows in sorted(grouped.items()):
            first = rows[0]
            key = lambda row: (row.boot, row.node, row.core, row.task, row.domain,
                               row.generation, row.type)
            if any(key(row) != key(first) for row in rows):
                raise ValueError("commit source or type changed within recording group")
            if any(current.dispatch_ns < previous.dispatch_ns or current.commit <= previous.commit
                   for previous, current in zip(rows, rows[1:])):
                raise ValueError("nonmonotonic committed group")
            name = names[slot]
            dtype = np.dtype(TYPES[first.type])
            samples = np.asarray([row.bits for row in rows],
                                 dtype=np.dtype(f"<u{dtype.itemsize}")).view(dtype)
            stamps = np.asarray([row.dispatch_ns for row in rows], dtype=np.float64) / 1e9
            signals = [asammdf.Signal(samples, stamps, name=name)]
            fields = {
                "Quality": ("u1", "quality"), "Type": ("u1", "type"),
                "SourceNs": ("<u8", "source_ns"), "SourceSeq": ("<u4", "source_seq"),
                "Epoch": ("<u4", "epoch"), "Node": ("u1", "node"),
                "Core": ("u1", "core"), "Task": ("<u4", "task"),
                "Domain": ("<u2", "domain"), "Generation": ("<u4", "generation"),
                "Commit": ("<u8", "commit"), "Release": ("<u8", "release"),
                "DispatchNs": ("<u8", "dispatch_ns"),
                "CaptureDroppedBefore": ("<u4", "dropped_before"),
            }
            for field, (component_type, attr) in fields.items():
                values = np.asarray([getattr(row, attr) for row in rows], dtype=component_type)
                signals.append(asammdf.Signal(values, stamps, name=f"{name}.{field}"))
            for offset in (0, 8):
                boot = np.asarray([int.from_bytes(row.boot[offset:offset + 8], "big")
                                   for row in rows], dtype="<u8")
                signals.append(asammdf.Signal(boot, stamps, name=f"{name}.Boot{offset}"))
            recording.append(signals, common_timebase=True)
        recording.save(path, overwrite=True)
