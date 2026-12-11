"""Reproduce the native library and pool comparison with independent readback."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
import warnings

import numpy as np
from mdfreader import Mdf


def reference(rows, channel):
    with np.errstate(over="ignore"):
        bits = ((rows.astype(np.uint64) - 1) << np.uint64(32)) | np.uint64(channel)
        bits += np.uint64(0x9E3779B97F4A7C15)
        bits = (bits ^ (bits >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        bits = (bits ^ (bits >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        return bits ^ (bits >> np.uint64(31))


def verify(path, result):
    count, group = result["channels"], result["group_width"]
    checked = range(count) if count * result["source_rows"] <= 2_000_000 else sorted({
        0, 1, count // 4, count // 2, count - 2, count - 1})
    requested = [f"{prefix}.{i // group}" for i in checked for prefix in ("Commit", "SourceNs", "LostBefore")]
    requested += [f"Signal.{i}{suffix}" for i in checked for suffix in ("", ".Quality", ".Local")]
    with warnings.catch_warnings(record=True) as messages:
        mdf = Mdf(str(path), channel_list=set(requested))
    for channel in checked:
        group_id = channel // group
        name = f"Signal.{channel}"
        seq = mdf.get_channel_data(f"Commit.{group_id}")
        if (len(seq) != result["records_written"] // ((count + group - 1) // group)
                or np.any(seq[1:] <= seq[:-1])):
            raise ValueError(f"{name}: commit sequence or length mismatch")
        if not np.array_equal(mdf.get_channel_data(f"SourceNs.{group_id}"),
                              (seq - 1) * (1_000_000_000 // (result["hz"] or 2000))):
            raise ValueError("exact source time mismatch")
        if result["pool_mib"]:
            loss = np.diff(np.concatenate(([np.uint64(0)], seq))) - 1
            if not np.array_equal(mdf.get_channel_data("LostBefore.0"), loss):
                raise ValueError("lost-before metadata mismatch")
        bits = reference(seq, channel)
        size = result["scalar_bytes"] or 1 << (channel % 4)
        width_policy = {1: lambda: bits.astype(np.uint8),
                        2: lambda: bits.astype(np.uint16),
                        4: lambda: (bits >> 40).astype(np.float32) / 256,
                        8: lambda: (bits >> 12).astype(np.float64) / 256}
        if (not np.array_equal(mdf.get_channel_data(name), width_policy[size]())
                or not np.array_equal(mdf.get_channel_data(name + ".Quality"), np.where((bits & 7) == 0, 9, 1))
                or not np.array_equal(mdf.get_channel_data(name + ".Local"), (bits >> 8) & 1)):
            raise ValueError(f"{name}: values, source quality or local quality mismatch")
    return len(checked), sorted({str(message.message) for message in messages})


def cases(mode):
    if mode == "screen":
        for width in (32, 128, 512, 1024):
            for scalar in (4, 8, 0):
                yield f"screen-{width}-{scalar}", (width, width, 2048, 0, scalar, 0, 0, 0, 0)
        yield "capacity-32768", (32768, 512, 2, 0, 4, 0, 0, 0, 0)
        for hz in (100, 500, 1000, 2000, 4000):
            yield f"pace-{hz}", (1024, 1024, 2 * hz, hz, 4, 0, 0, 0, 0)
    elif mode == "pool":
        for kib, mib in zip((64, 256, 512, 1024), (16, 32, 64, 128)):
            yield f"pool-{kib}k-{mib}m", (512, 512, 2048, 0, 4, kib, mib, 0, 0)
        yield "stall-overflow", (512, 512, 18000, 0, 4, 64, 16, 350, 0)
        yield "controllable-failure", (512, 512, 2048, 0, 4, 64, 16, 0, 4)
        for length in (1, 2, 5, 10, 30):
            yield f"segment-{length}s-logical", (512, 512, length * 500, 0, 4, 0, 0, 0, 0)
    elif mode == "fastpool":
        yield "paced-pool-2048k-f32-10s", (1024, 1024, 20000, 2000, 4, 64, 16, 0, 0)
    elif mode == "fast":
        yield "paced-2048k-f32-10s", (1024, 1024, 20000, 2000, 4, 0, 0, 0, 0)
    else:
        yield "sustained-512k-f32", (1024, 1024, 30000, 500, 4, 0, 0, 0, 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("mode", choices=("screen", "pool", "sustained", "fast", "fastpool"))
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    evidence = []
    for name, config in cases(args.mode):
        with TemporaryDirectory(prefix="vclp-native-recording-") as directory:
            path = Path(directory) / "recording.mf4"
            start = perf_counter()
            command = [str(args.binary.resolve()), str(path), *map(str, config)]
            with (Path(directory) / "report").open("w+") as output, subprocess.Popen(
                    command, stdout=output) as child:
                _, status, usage = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
                if child.returncode:
                    raise subprocess.CalledProcessError(child.returncode, command)
                output.seek(0)
                result = json.load(output)
            wall = perf_counter() - start
            start = perf_counter()
            groups = (result["channels"] + result["group_width"] - 1) // result["group_width"]
            values = result["records_written"] * result["channels"] // groups
            size = path.stat().st_size
            checked, reader_warnings = verify(path, result)
            evidence.append(dict(result, case=name, args=list(config), wall_s=wall,
                                 finalized_values=values, finalized_values_per_s=values / wall,
                                 bytes=size, bytes_per_value=size / values, file_bytes_per_s=size / wall,
                                 user_cpu_s=usage.ru_utime, kernel_cpu_s=usage.ru_stime,
                                 peak_rss_kib=usage.ru_maxrss,
                                 independently_verified_channels=checked,
                                 independent_readback_s=perf_counter() - start,
                                 reader_warnings=reader_warnings))
            args.report.write_text(json.dumps(evidence, indent=2) + chr(10))
            print(name, round(values / wall), size, result["status"], flush=True)


if __name__ == "__main__":
    main()
