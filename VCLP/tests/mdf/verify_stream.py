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


def verify(path: Path, channels: int, rate_hz: int, duration_s: int) -> dict:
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
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "target": "Linux host", "reader_version": version("mdfreader"),
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "file_sha256": digest, "channels": channels, "rate_hz": rate_hz,
        "duration_s": duration_s, "checked_user_samples": channels * expected_count,
        "checked_quality_samples": channels * expected_count,
        "reader_wall_s": time.perf_counter() - start, "outcome": "pass",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--channels", type=int, required=True)
    parser.add_argument("--rate-hz", type=int, required=True)
    parser.add_argument("--duration-s", type=int, required=True)
    args = parser.parse_args()
    result = verify(args.file, args.channels, args.rate_hz, args.duration_s)
    report = args.file.with_suffix(".verify.json")
    report.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
