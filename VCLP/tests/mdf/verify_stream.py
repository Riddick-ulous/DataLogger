"""Independently verify every user channel of a paced MDF4 stream file."""

import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import time

import mdfreader
import numpy as np


SYSTEM_CHANNELS = (
    "System.Logging.State", "System.Logging.Dropped", "System.CPU.Load",
    "System.RAM.Used", "System.Queue.HighWater", "System.CAN.Load",
    "System.CAN.Errors", "System.Clock.Quality", "System.Storage.Free",
    "System.Power.Voltage",
)


def verify(path: Path, channels: int, rate_hz: int, duration_s: int,
           can_frames_per_bus_s: int = 0) -> dict:
    if not 0 <= can_frames_per_bus_s <= 100_000:
        raise ValueError("invalid four-bus profile")
    start = time.perf_counter()
    reader = mdfreader.Mdf(str(path))
    expected_count = rate_hz * duration_s
    timestamps = np.arange(expected_count, dtype=np.float64) / rate_hz
    increments = np.arange(expected_count, dtype=np.float32) * np.float32(0.25)
    quality = np.ones(expected_count, dtype=np.uint8)
    user_names = {name for name in reader if name.startswith("User.") and
                  not name.endswith(".quality")}
    quality_names = {name for name in reader if name.endswith(".quality")}
    if len(user_names) != channels or len(quality_names) != channels:
        raise AssertionError("independent reader channel count mismatch")
    for channel in range(channels):
        name = f"User.{channel:05d}"
        if not np.array_equal(reader.get_channel_data(name),
                              increments + np.float32(channel)):
            raise AssertionError(f"value gap or mismatch: {name}")
        if not np.array_equal(reader.get_channel_data(name + ".quality"), quality):
            raise AssertionError(f"quality gap or mismatch: {name}")
        master = reader.get_channel_master(name)
        if reader.get_channel_master(name + ".quality") != master:
            raise AssertionError(f"quality timebase mismatch: {name}")
        if channel == 0 and not np.allclose(reader.get_channel_data(master), timestamps,
                                            rtol=0, atol=1e-9):
            raise AssertionError("timebase mismatch")
    if duration_s > 0:
        can_ids = reader.get_channel_data("CAN_DataFrame.ID")
        lengths = reader.get_channel_data("CAN_DataFrame.DataLength")
        dlcs = reader.get_channel_data("CAN_DataFrame.DLC")
        ide = reader.get_channel_data("CAN_DataFrame.IDE")
        buses = reader.get_channel_data("CAN_DataFrame.BusChannel")
        source_ns = reader.get_channel_data("CAN_DataFrame.SourceNs")
        payloads = reader.get_channel_data("CAN_DataFrame.DataBytes")
        if can_frames_per_bus_s:
            count = duration_s * 4 * can_frames_per_bus_s
            index = np.arange(count, dtype=np.uint64)
            bus = index % 4
            ordinal = index // 4
            expected_can_ns = (ordinal // can_frames_per_bus_s) * 1_000_000_000 + (
                ordinal % can_frames_per_bus_s) * (1_000_000_000 // can_frames_per_bus_s)
            local_ordinal = ordinal % can_frames_per_bus_s
            expected_ids = (0x200 + bus * 0x100 + local_ordinal % 0x100).astype(np.uint32)
            if not np.array_equal(can_ids, expected_ids) or not np.array_equal(
                lengths, np.full(count, 8, dtype=np.uint8)
            ) or not np.array_equal(dlcs, np.full(count, 8, dtype=np.uint8)) or not np.array_equal(
                ide, np.zeros(count, dtype=np.uint8)
            ) or not np.array_equal(buses, bus.astype(np.uint8)):
                raise AssertionError("four-bus CAN IDs or lengths mismatch")
            for position in range(count):
                if bytes(payloads[position])[:8] != bytes(((position % (4 * can_frames_per_bus_s)) + byte) % 256 for byte in range(8)):
                    raise AssertionError(f"four-bus CAN payload mismatch at {position}")
        else:
            if not np.array_equal(can_ids, np.tile([0x123, 0x456, 0x1ABCDE], duration_s)) or not np.array_equal(
                lengths, np.tile([0, 8, 64], duration_s)
            ) or not np.array_equal(dlcs, np.tile([0, 8, 15], duration_s)) or not np.array_equal(
                ide, np.tile([0, 0, 1], duration_s)
            ) or not np.array_equal(buses, np.ones(duration_s * 3, dtype=np.uint8)):
                raise AssertionError("Raw CAN IDs or lengths mismatch")
            expected_can_ns = np.repeat(np.arange(duration_s, dtype=np.uint64) * 1_000_000_000,
                                        3) + np.tile([0, 100_000_000, 200_000_000], duration_s)
        if not np.array_equal(source_ns, expected_can_ns):
            raise AssertionError("Raw CAN source time mismatch")
        can_master = reader.get_channel_master("CAN_DataFrame.ID")
        if not np.allclose(reader.get_channel_data(can_master), expected_can_ns / 1e9,
                           rtol=0, atol=1e-9):
            raise AssertionError("Raw CAN timebase mismatch")
        if not can_frames_per_bus_s:
            for second in range(duration_s):
                if bytes(payloads[second * 3]) != bytes(64) or bytes(payloads[second * 3 + 1])[:8] != bytes(range(8)) or bytes(
                    payloads[second * 3 + 2]
                ) != bytes(range(64)):
                    raise AssertionError(f"Raw CAN payload mismatch at {second}")
        if not np.array_equal(reader.get_channel_data("Event.Code"),
                              np.ones(duration_s, dtype=np.uint8)):
            raise AssertionError("event count or code mismatch")
        expected_event_ns = np.arange(duration_s, dtype=np.uint64) * 1_000_000_000 + 500_000_000
        if not np.array_equal(reader.get_channel_data("Event.source_ns"), expected_event_ns):
            raise AssertionError("event source time mismatch")
        dataset_ids = reader.get_channel_data("Event.DatasetID")
        for second in range(duration_s):
            if bytes(dataset_ids[second]) != hashlib.sha256(f"dataset:{second}".encode()).digest():
                raise AssertionError(f"dataset checkpoint mismatch at {second}")
        for index, name in enumerate(SYSTEM_CHANNELS):
            if not np.array_equal(reader.get_channel_data(name),
                                  np.arange(duration_s, dtype=np.float32) + index):
                raise AssertionError(f"provisional system channel mismatch: {name}")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "target": "Linux host", "reader_version": version("mdfreader"),
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "file_sha256": digest, "channels": channels, "rate_hz": rate_hz,
        "duration_s": duration_s, "checked_user_samples": channels * expected_count,
        "checked_quality_samples": channels * expected_count,
        "checked_raw_can_frames": (duration_s * 4 * can_frames_per_bus_s
                                   if can_frames_per_bus_s else duration_s * 3),
        "checked_events": duration_s,
        "checked_provisional_system_samples": duration_s * len(SYSTEM_CHANNELS),
        "reader_wall_s": time.perf_counter() - start, "outcome": "pass",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--channels", type=int, required=True)
    parser.add_argument("--rate-hz", type=int, required=True)
    parser.add_argument("--duration-s", type=int, required=True)
    parser.add_argument("--can-frames-per-bus-s", type=int, default=0)
    args = parser.parse_args()
    result = verify(args.file, args.channels, args.rate_hz, args.duration_s,
                    args.can_frames_per_bus_s)
    report = args.file.with_suffix(".verify.json")
    report.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
