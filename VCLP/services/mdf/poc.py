"""Bounded MDF 4.2 library interoperability probe; not the production writer."""

from pathlib import Path

import asammdf
import numpy as np


def write_probe(path: Path) -> None:
    """Write two rate groups with explicit quality and integer source time."""
    slow_ns = np.array([0, 1_000_000_000, 2_000_000_000], dtype=np.uint64)
    fast_ns = np.arange(2_000, dtype=np.uint64) * 500_000
    with asammdf.MDF(version="4.20") as mdf:
        mdf.append([
            asammdf.Signal(samples=np.array([10.0, 11.0, 12.0]),
                            timestamps=slow_ns / 1e9, name="Vehicle.Speed", unit="m/s"),
            asammdf.Signal(samples=np.array([1, 1, 3], dtype=np.uint8),
                            timestamps=slow_ns / 1e9, name="Vehicle.Speed.quality"),
            asammdf.Signal(samples=slow_ns, timestamps=slow_ns / 1e9,
                            name="Vehicle.Speed.source_ns", unit="ns"),
        ], common_timebase=True)
        mdf.append([
            asammdf.Signal(samples=np.arange(2_000, dtype=np.int32),
                            timestamps=fast_ns / 1e9, name="Dynamics.Counter"),
            asammdf.Signal(samples=fast_ns, timestamps=fast_ns / 1e9,
                            name="Dynamics.Counter.source_ns", unit="ns"),
        ], common_timebase=True)
        mdf.save(path, overwrite=True)
