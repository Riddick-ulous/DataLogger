"""Explicit WP3.04 host load experiment; not a release benchmark."""

import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import resource
import subprocess
import time

import asammdf
import mdfreader
import numpy as np


def run(output: Path, channels: int, rate_hz: int, duration_s: int,
        verify_all: bool = False) -> dict:
    if not (1 <= channels <= 32768 and 1 <= rate_hz <= 2000 and 1 <= duration_s <= 60):
        raise ValueError("profile outside bounded host experiment")
    sample_count = rate_hz * duration_s
    output.parent.mkdir(parents=True, exist_ok=True)
    timestamps = np.arange(sample_count, dtype=np.float64) / rate_hz
    increments = np.arange(sample_count, dtype=np.float32) * np.float32(0.25)
    quality = np.ones(sample_count, dtype=np.uint8)
    wall_start = time.perf_counter()
    cpu_start = time.process_time()
    signals = []
    for index in range(channels):
        signals.append(asammdf.Signal(samples=increments + np.float32(index),
                                      timestamps=timestamps, name=f"User.{index:05d}"))
        signals.append(asammdf.Signal(samples=quality, timestamps=timestamps,
                                      name=f"User.{index:05d}.quality"))
    with asammdf.MDF(version="4.20") as recording:
        recording.append(signals, common_timebase=True)
        recording.save(output, overwrite=True)
    write_wall_s = time.perf_counter() - wall_start
    write_cpu_s = time.process_time() - cpu_start
    metadata = mdfreader.Mdf(str(output), no_data_loading=True)
    user_names = {name for name in metadata if name.startswith("User.") and
                  not name.endswith(".quality")}
    quality_names = {name for name in metadata if name.endswith(".quality")}
    if len(user_names) != channels or len(quality_names) != channels:
        raise AssertionError("independent reader channel count mismatch")
    checked = list(range(channels)) if verify_all else sorted({0, channels // 2, channels - 1})
    reader_start = time.perf_counter()
    full_reader = mdfreader.Mdf(str(output)) if verify_all else None
    for index in checked:
        name = f"User.{index:05d}"
        subset = full_reader if full_reader is not None else mdfreader.Mdf(
            str(output), channel_list=[name, name + ".quality"])
        values = subset.get_channel_data(name)
        flags = subset.get_channel_data(name + ".quality")
        master_name = subset.get_channel_master(name)
        if subset.get_channel_master(name + ".quality") != master_name:
            raise AssertionError(f"quality timebase mismatch: {name}")
        if index == checked[0] and not np.allclose(
            subset.get_channel_data(master_name), timestamps, rtol=0, atol=1e-9
        ):
            raise AssertionError("independent reader timebase mismatch")
        if len(values) != sample_count or not np.array_equal(
            values, increments + np.float32(index)
        ) or not np.array_equal(flags, quality):
            raise AssertionError(f"independent reader mismatch: {name}")
    reader_wall_s = time.perf_counter() - reader_start
    with output.open("rb") as stream:
        file_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    result = {
        "target": "Linux host", "format": "MDF 4.20",
        "capture_mode": "offline synthetic samples, not a sustained 60-second ingest run",
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "writer_version": version("asammdf"), "reader_version": version("mdfreader"),
        "channels": channels,
        "quality_channels": channels, "rate_hz": rate_hz, "duration_s": duration_s,
        "user_samples": channels * sample_count, "verified_channel_count": len(checked),
        "verification_mode": "all" if verify_all else "first-middle-last",
        "write_wall_s": write_wall_s, "write_cpu_s": write_cpu_s,
        "reader_wall_s": reader_wall_s,
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "file_bytes": output.stat().st_size, "file_sha256": file_sha256,
        "outcome": "pass",
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channels", type=int, required=True)
    parser.add_argument("--rate-hz", type=int, required=True)
    parser.add_argument("--duration-s", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify-all", action="store_true")
    arguments = parser.parse_args()
    result = run(arguments.output, arguments.channels, arguments.rate_hz,
                 arguments.duration_s, arguments.verify_all)
    report = arguments.output.with_suffix(".json")
    report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
