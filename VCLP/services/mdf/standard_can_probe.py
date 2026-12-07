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


def append_standard_can(mdf: asammdf.MDF) -> int:
    """Append one CAN bus-event group covering Classic and CAN FD payloads."""
    frames, timestamps = can_batch(0)
    source = Source("CAN1", "CAN1", "CAN bus 1", Source.SOURCE_BUS, Source.BUS_TYPE_CAN)
    signal = asammdf.Signal(samples=frames, timestamps=timestamps,
                            name="CAN_DataFrame")
    signal.source = source
    return mdf.append(signal, acq_source=source, common_timebase=True)


def write_standard_can_probe(path: Path) -> None:
    with asammdf.MDF(version="4.20") as mdf:
        append_standard_can(mdf)
        mdf.save(path, overwrite=True)
