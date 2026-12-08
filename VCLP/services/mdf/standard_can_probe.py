"""Standard MDF4 CAN Bus Logging interoperability probe, not the VCLP writer."""

from pathlib import Path

import asammdf
from asammdf.blocks.source_utils import Source
import numpy as np


CAN_DTYPE = np.dtype([
        ("CAN_DataFrame.ID", "<u4"), ("CAN_DataFrame.IDE", "u1"),
        ("CAN_DataFrame.DLC", "u1"), ("CAN_DataFrame.DataLength", "u1"),
        ("CAN_DataFrame.DataBytes", "u1", (64,)),
        ("CAN_DataFrame.BusChannel", "u1"),
        ("CAN_DataFrame.SourceNs", "<u8"),
    ])


def can_batch(second: int) -> tuple[np.ndarray, np.ndarray]:
    """Three synthetic frames in one second; returns frames and time axis."""
    if second < 0:
        raise ValueError("negative batch")
    frames = np.zeros(3, dtype=CAN_DTYPE)
    for field, values in (("ID", [0x123, 0x456, 0x1ABCDE]),
                          ("IDE", [0, 0, 1]), ("DLC", [0, 8, 15]),
                          ("DataLength", [0, 8, 64]),
                          ("BusChannel", [1, 1, 1]),
                          ("SourceNs", [second * 1_000_000_000,
                                        second * 1_000_000_000 + 100_000_000,
                                        second * 1_000_000_000 + 200_000_000])):
        frames[f"CAN_DataFrame.{field}"] = values
    frames["CAN_DataFrame.DataBytes"][1, :8] = np.arange(8, dtype=np.uint8)
    frames["CAN_DataFrame.DataBytes"][2] = np.arange(64, dtype=np.uint8)
    return frames, frames["CAN_DataFrame.SourceNs"].astype(np.float64) / 1e9


def four_bus_batch(second: int, frames_per_bus: int) -> tuple[np.ndarray, np.ndarray]:
    """Deterministic host load, evenly spaced on four native logical buses.

    This is a logging input profile, not a physical 1/4-Mbit/s bus model.
    """
    if second < 0 or not 1 <= frames_per_bus <= 100_000:
        raise ValueError("invalid four-bus profile")
    count = 4 * frames_per_bus
    frames = np.zeros(count, dtype=CAN_DTYPE)
    index = np.arange(count, dtype=np.uint64)
    bus = index % 4
    ordinal = index // 4
    source_ns = np.uint64(second) * 1_000_000_000 + ordinal * (1_000_000_000 // frames_per_bus)
    frames["CAN_DataFrame.ID"] = (0x200 + bus * 0x100 + ordinal % 0x100).astype(np.uint32)
    frames["CAN_DataFrame.DLC"] = 8
    frames["CAN_DataFrame.DataLength"] = 8
    frames["CAN_DataFrame.BusChannel"] = bus.astype(np.uint8)
    frames["CAN_DataFrame.SourceNs"] = source_ns
    frames["CAN_DataFrame.DataBytes"][:, :8] = (index[:, None] + np.arange(8)) % 256
    return frames, source_ns.astype(np.float64) / 1e9


def append_standard_can(mdf: asammdf.MDF, frames=None, timestamps=None) -> int:
    """Append one CAN bus-event group covering Classic and CAN FD payloads."""
    if frames is None or timestamps is None:
        frames, timestamps = can_batch(0)
    label = "CAN0-3" if len(frames) > 3 else "CAN1"
    source = Source(label, label, label, Source.SOURCE_BUS, Source.BUS_TYPE_CAN)
    signal = asammdf.Signal(samples=frames, timestamps=timestamps,
                            name="CAN_DataFrame")
    signal.source = source
    return mdf.append(signal, acq_source=source, common_timebase=True)


def write_standard_can_probe(path: Path) -> None:
    with asammdf.MDF(version="4.20") as mdf:
        append_standard_can(mdf)
        mdf.save(path, overwrite=True)
