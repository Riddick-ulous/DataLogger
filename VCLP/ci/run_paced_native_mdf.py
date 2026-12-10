"""Profile the paced native task to Store, Capture and MDF host fixture."""
import argparse
from collections import Counter
import json
from pathlib import Path
import resource
import subprocess
from struct import Struct
import sys
from tempfile import TemporaryFile
from time import perf_counter, process_time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from mdfreader import Mdf

from services.mdf.committed import Observation
from services.mdf.segment_writer import SegmentWriter, Window

HEADER = Struct("<16sBBIHQQQIIHB32s")
VALUE = Struct("<HQQIIBB")


def run(args):
    names = {slot: f"Fanout.{slot}" for slot in range(1, 1025)}
    writer = SegmentWriter(args.out, names, window_limit=args.window_ticks * len(names),
                           depth=args.depth, group_channels=args.group_channels, profile=True)
    rows = []
    accepted_ticks, rejected_ticks = [], []
    window_start = read_s = decode_s = pipe_bytes = 0
    start, cpu = perf_counter(), process_time()
    with TemporaryFile() as stderr, subprocess.Popen(
            [ROOT / "build/host/vclp_runtime_capture_fixture", "--paced-fanout",
             str(args.hz), str(args.seconds)], stdout=subprocess.PIPE, stderr=stderr) as child:
        try:
            while True:
                begin = perf_counter()
                header = child.stdout.read(HEADER.size)
                if not header:
                    break
                boot, node, core, task, domain, release, commit, ns, generation, gap, count, rev, digest = (
                    HEADER.unpack(header))
                if count != 512 or rev not in (0, 1) or task not in (9, 10):
                    raise ValueError("unexpected paced fixture packet")
                block = child.stdout.read(count * VALUE.size)
                if len(block) != count * VALUE.size:
                    raise ValueError("truncated paced fixture packet")
                pipe_bytes += len(header) + len(block)
                read_s += perf_counter() - begin
                begin = perf_counter()
                identity = (boot, node, core, task, domain, release, commit, ns, generation, gap)
                rows.extend(Observation(*identity, *value, parameter_revision=digest if rev else b"")
                            for value in VALUE.iter_unpack(block))
                decode_s += perf_counter() - begin
                if task == 10 and (release % args.window_ticks == 0 or release == args.hz * args.seconds):
                    ticks = (window_start + 1, release)
                    ok = writer.submit(Window(tuple(rows), end_ns=ns))
                    (accepted_ticks if ok else rejected_ticks).append(ticks)
                    rows.clear()
                    window_start = release
            if rows or window_start != args.hz * args.seconds or child.wait(timeout=5):
                raise RuntimeError("native run failed or ended before the last complete window")
            stderr.seek(0)
            native = json.load(stderr)
        except BaseException as error:
            writer.fail_input(error)
            child.kill()
            raise
        finally:
            capture = writer.close()
    wall = perf_counter() - start
    cpu_s = process_time() - cpu
    samples = 0
    readback_start = perf_counter()
    for number, (first, last) in enumerate(accepted_ticks):
        path = args.out / f"segment_{number:06d}.mf4"
        recording = Mdf(str(path))
        reference = np.arange(first, last + 1, dtype=np.uint64)
        time_ns = (reference - 1) * 1_000_000_000 // args.hz
        for slot, name in names.items():
            raw = recording.get_channel_data(name)
            if (not np.array_equal(raw, reference + slot) or
                    not np.array_equal(recording.get_channel_data(f"{name}.Commit"), reference) or
                    not np.all(recording.get_channel_data(f"{name}.Quality") == 1) or
                    not np.all(recording.get_channel_data(f"{name}.Core") == (slot - 1) // 512)
                    or not np.array_equal(recording.get_channel_data(f"{name}.SourceNs"), time_ns)
                    or not np.array_equal(recording.get_channel_data(f"{name}.DispatchNs"), time_ns)
                    or not np.all(recording.get_channel_data(f"{name}.Boot0") == (1 << 56))
                    or not np.all(recording.get_channel_data(f"{name}.Generation") == 3)):
                raise RuntimeError(f"MDF differs from native reference: {path.name} {name}")
            samples += len(raw)
    timings = Counter()
    for segment in writer.timings:
        timings.update(segment)
    child_usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return dict(native, duration_requested_s=args.seconds, wall_through_finalize_s=wall,
                native_values_per_s=native["values_published"] / native["native_wall_s"],
                logged_values_per_s=samples / wall, values_independently_read=samples,
                mdf_channels=len(names), group_channels=args.group_channels, readback_ok=True,
                rejected_windows=rejected_ticks, pipe_bytes=pipe_bytes, python_read_s=read_s,
                python_decode_s=decode_s, mdf_profile_s=dict(timings),
                independent_reader_wall_s=perf_counter() - readback_start, capture=capture,
                python_cpu_s=cpu_s, child_cpu_s=child_usage.ru_utime + child_usage.ru_stime,
                python_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                child_peak_rss_kib=child_usage.ru_maxrss,
                mdf_bytes_per_s=capture["bytes_committed"] / wall)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hz", type=int, default=100)
    parser.add_argument("--seconds", type=int, default=10)
    parser.add_argument("--window-ticks", type=int, default=100)
    parser.add_argument("--group-channels", type=int, default=16)
    parser.add_argument("--depth", type=int, default=4)
    args = parser.parse_args()
    if not (1 <= args.hz <= 2000 and 1 <= args.seconds <= 60 and 1 <= args.window_ticks <= 500):
        parser.error("profile outside admitted fixture bounds")
    report = run(args)
    payload = json.dumps(report, indent=2)
    (args.out / "report.json").write_text(payload + chr(10))
    print(payload)


if __name__ == "__main__":
    main()
