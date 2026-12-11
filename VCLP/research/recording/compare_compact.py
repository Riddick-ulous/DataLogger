"""Equivalent compact A-profile smoke for Python reference and native candidate."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import numpy as np
from asammdf import MDF, Signal

from bench_native import reference, verify


def python_file(path, channels, rows):
    sequences = np.arange(1, rows + 1, dtype="<u8")
    ns = (sequences - 1) * 500_000
    master = ns.astype("<f8") / 1e9
    fields = [("CaptureNs", ns), ("DispatchNs", ns), ("SourceNs", ns),
              ("Commit", sequences), ("Release", sequences),
              ("SourceSeq", sequences.astype("<u4")), ("LostBefore", np.zeros(rows, "<u4")),
              ("RevisionRef", np.zeros(rows, "<u4"))]
    signals = [Signal(values, master, name=f"{name}.0") for name, values in fields]
    for slot in range(channels):
        bits = reference(sequences, slot)
        name = f"Signal.{slot}"
        signals.extend([
            Signal((bits >> 40).astype("<f4") / np.float32(256), master, name=name),
            Signal(np.where((bits & 7) == 0, 9, 1).astype("u1"), master, name=name + ".Quality"),
            Signal(((bits >> 8) & 1).astype("u1"), master, name=name + ".Local"),
        ])
    with MDF(version="4.20") as recording:
        recording.append(signals, common_timebase=True)
        recording.save(path, overwrite=True)
    with path.open("rb") as file:
        os.fsync(file.fileno())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    evidence = []
    channels, rows = 512, 2048
    for implementation in ("asammdf-compact", "mdflib-compact"):
        with TemporaryDirectory() as work:
            path = Path(work) / "screen.mf4"
            wall, cpu = perf_counter(), process_time()
            if implementation == "asammdf-compact":
                python_file(path, channels, rows)
                result = dict(channels=channels, group_width=channels, source_rows=rows,
                              records_written=rows, scalar_bytes=4, hz=0, pool_mib=0)
            else:
                result = json.loads(subprocess.check_output([args.binary, path, *map(str, (
                    channels, channels, rows, 0, 4, 0, 0, 0, 0))], text=True))
            wall, cpu = perf_counter() - wall, process_time() - cpu
            verified, reader_warnings = verify(path, result)
            evidence.append(dict(implementation=implementation, wall_s=wall, python_cpu_s=cpu,
                                 values_per_s=channels * rows / wall, bytes=path.stat().st_size,
                                 channels_verified=verified, native_metrics=result if
                                 implementation.startswith("mdflib") else None,
                                 reader_warnings=reader_warnings))
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
