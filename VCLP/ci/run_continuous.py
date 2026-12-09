"""Run the connected virtual CAN, native app, measurement and MDF host profile."""
import argparse
import hashlib
import json
from pathlib import Path
import resource
import subprocess
import sys
from time import perf_counter, process_time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import mdfreader

from core.catalog.catalog import Catalog
from services.capture.fanout import ObservationFanout
from services.mdf.segment_writer import SegmentWriter
from services.mdf.session_probe import scan_probe_session
from services.standards.committed_measurement import Access, CommittedMeasurement
from services.standards.xcp_mapping import XcpAddressMap
from simulation.virtual_ecu.continuous import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--frames", type=int, default=6000)
    parser.add_argument("--unpaced", action="store_true")
    args = parser.parse_args()
    source_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                            text=True).strip()
    build = ROOT / "build/host"
    catalog = Catalog.load((build / "generated_virtual_bindings.catalog.json").read_bytes(), 3)
    mapping = XcpAddressMap(catalog, 3)
    fanout = ObservationFanout({"fast": 2, "stalled": 1})
    writer = SegmentWriter(args.out, {1: "Derived"}, depth=32)
    expected = hashlib.sha256()
    session = None
    active_boot = None
    measured = 0

    def observe(boot, rows):
        nonlocal session, active_boot, measured
        fanout.publish(boot, rows)
        _, batch = fanout.take("fast")
        if boot != active_boot:
            active_boot = boot
            if session:
                session.retire()
            session = CommittedMeasurement(mapping, 3, catalog.sha256,
                                           extension=0x80, boot=bytes.fromhex(boot))
        session.publish(batch)
        expected.update(session.read(Access(0x80, 2, 8), 3, catalog.sha256))
        measured += 1

    def invalidate(boot, _time):
        if session is not None and boot == active_boot:
            session.retire()

    start, cpu = perf_counter(), process_time()
    child_cpu = resource.getrusage(resource.RUSAGE_CHILDREN)
    try:
        latencies = run(build / "vclp_virtual_runtime", writer, frames=args.frames,
                        frames_per_segment=100, paced=not args.unpaced, observation=observe,
                        invalidate=invalidate,
                        reboot_at=tuple(sorted({i for i in (args.frames // 3, args.frames * 2 // 3)
                                                if 0 < i < args.frames})))
    finally:
        status = writer.close()
    wall = perf_counter() - start
    cpu = process_time() - cpu
    child = resource.getrusage(resource.RUSAGE_CHILDREN)
    scan = scan_probe_session(args.out)
    actual = hashlib.sha256()
    raw, decoded = 0, 0
    for name in sorted(scan["complete"]):
        recording = mdfreader.Mdf(str(args.out / name))
        values = recording.get_channel_data("Derived")
        decoded += len(values)
        actual.update(values.astype("<f8").tobytes())
        raw += len(recording.get_channel_data("CAN_DataFrame.ID"))
    latencies = sorted(latencies)
    report = {
        "source_commit": source_commit,
        "frames": raw, "recorded_outputs": decoded, "measurements": measured,
        "duration_wall_s": wall, "frames_per_wall_second": raw / wall,
        "python_cpu_s": cpu, "native_child_cpu_s": child.ru_utime + child.ru_stime -
            child_cpu.ru_utime - child_cpu.ru_stime,
        "python_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "native_children_peak_rss_kib": child.ru_maxrss,
        "mdf_bytes_per_wall_second": status["bytes_committed"] / wall,
        "host_round_trip_latency_ns": {label: latencies[int((len(latencies) - 1) * fraction)]
            for label, fraction in (("p50", .5), ("p95", .95), ("p99", .99), ("max", 1))},
        "latency_sample_count": len(latencies), "capture": status,
        "measurement_queue_drops": fanout.drops,
        "measurement_matches_independent_mdf": expected.digest() == actual.digest(),
    }
    (args.out / "host_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if (status["status"] != "COMPLETE" or decoded != measured or raw != args.frames or
            not report["measurement_matches_independent_mdf"] or
            any(errors for kind, errors in scan.items() if kind != "complete")):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
