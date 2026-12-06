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
        raw_ns = np.array([0, 100_000_000, 200_000_000], dtype=np.uint64)
        payload = np.zeros((3, 64), dtype=np.uint8)
        payload[1, :8] = np.arange(8, dtype=np.uint8)
        payload[2] = np.arange(64, dtype=np.uint8)
        mdf.append([
            asammdf.Signal(samples=np.array([0x123, 0x456, 0x1ABCDE], dtype=np.uint32),
                            timestamps=raw_ns / 1e9, name="RawCAN.ID"),
            asammdf.Signal(samples=np.array([0, 8, 64], dtype=np.uint8),
                            timestamps=raw_ns / 1e9, name="RawCAN.Length"),
            asammdf.Signal(samples=payload, timestamps=raw_ns / 1e9,
                            name="RawCAN.DataBytes"),
            asammdf.Signal(samples=raw_ns, timestamps=raw_ns / 1e9,
                            name="RawCAN.source_ns", unit="ns"),
        ], common_timebase=True)
        event_ns = np.array([50_000_000, 150_000_000], dtype=np.uint64)
        dataset_id = np.tile(np.arange(32, dtype=np.uint8), (2, 1))
        mdf.append([
            asammdf.Signal(samples=np.array([1, 2], dtype=np.uint8),
                            timestamps=event_ns / 1e9, name="Event.Code"),
            asammdf.Signal(samples=dataset_id, timestamps=event_ns / 1e9,
                            name="Event.DatasetID"),
            asammdf.Signal(samples=event_ns, timestamps=event_ns / 1e9,
                            name="Event.source_ns", unit="ns"),
        ], common_timebase=True)
        mdf.save(path, overwrite=True)
