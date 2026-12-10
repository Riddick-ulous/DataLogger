"""Measure admitted native fan-out through Capture and independent MDF readback."""
import argparse
import json
from pathlib import Path
import resource
import subprocess
import sys
from time import perf_counter, process_time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mdfreader import Mdf
from services.mdf.committed import Observation
from services.mdf.segment_writer import SegmentWriter, Window


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--group-channels", type=int, default=1)
    args = parser.parse_args()
    start, cpu = perf_counter(), process_time()
    native = subprocess.run([ROOT / "build/host/vclp_runtime_capture_fixture", "--fanout-export"],
                            check=True, capture_output=True, text=True, timeout=15)
    exported = perf_counter()
    observations = tuple(Observation.from_native_line(line) for line in native.stdout.splitlines())
    names = {row.slot: f"Fanout.{row.slot}" for row in observations}
    report = json.loads(native.stderr)
    admitted = perf_counter()
    writer = SegmentWriter(args.out, names, window_limit=len(observations),
                           group_channels=args.group_channels, profile=True)
    try:
        if not writer.submit(Window(observations)):
            raise RuntimeError("fan-out window rejected")
    finally:
        capture = writer.close()
    finalized = perf_counter()
    wall = finalized - start
    if capture["status"] != "COMPLETE":
        raise RuntimeError(capture)
    mdf = Mdf(str(args.out / "segment_000000.mf4"))
    for slot, name in names.items():
        expected = list(range(slot + 1, slot + 1 + report["native_releases"]))
        if mdf.get_channel_data(name).tolist() != expected:
            raise RuntimeError(f"MDF differs from independent fan-out reference at slot {slot}")
    report.update(source_report_includes_export=True, reference_reader="mdfreader",
                  mdf_channels=len(names), elapsed_through_mdf_s=wall,
                  native_export_wall_s=exported - start, decode_wall_s=admitted - exported,
                  writer_finalize_wall_s=finalized - admitted,
                  independent_reader_wall_s=perf_counter() - finalized,
                  values_per_second_through_mdf=len(observations) / wall,
                  capture=capture, mdf_profile=writer.timings, group_channels=args.group_channels, python_cpu_s=process_time() - cpu,
                  python_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
