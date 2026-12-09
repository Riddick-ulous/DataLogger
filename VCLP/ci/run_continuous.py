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



class CountingSink:
    """Reference timing run with identical source/measurement and no file writes."""
    bytes_committed = 0
    failed_observations = dropped_observations = terminal_loss = 0
    failure = None

    def __init__(self, directory, limit):
        directory.mkdir(parents=True, exist_ok=False)
        self.limit = limit
        self.raw = self.observations = 0

    def submit(self, window):
        self.raw += len(window.raw)
        self.observations += len(window.observations)
        self.terminal_loss += window.terminal_loss
        return True

    def fail_input(self, error):
        self.failure = str(error)

    def close(self):
        return {"status": "INCOMPLETE" if self.failure or self.terminal_loss else "COMPLETE",
                "bytes_committed": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--frames", type=int)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--rate", type=int, choices=(100, 1000, 5000, 20000), default=100)
    parser.add_argument("--buses", type=int, choices=(2, 4), default=2)
    parser.add_argument("--window", type=int, default=100)
    parser.add_argument("--no-file-io", action="store_true", help="measure native and observer path without MDF I/O")
    parser.add_argument("--unpaced", action="store_true")
    args = parser.parse_args()
    args.frames = args.frames if args.frames is not None else args.seconds * args.rate
    if args.frames < 1 or args.window < 1:
        parser.error("frames and window must be positive")
    if args.rate == 20000 and args.buses != 4:
        parser.error("20,000 frames/s requires four logical buses")
    source_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                            text=True).strip()
    build = ROOT / "build/host"
    catalog = Catalog.load((build / "generated_virtual_bindings.catalog.json").read_bytes(), 3)
    mapping = XcpAddressMap(catalog, 3)
    fanout = ObservationFanout({"fast": 2, "stalled": 1})
    writer = (CountingSink(args.out, args.window) if args.no_file_io else
              SegmentWriter(args.out, {1: "Derived"}, depth=32, window_limit=args.window))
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
                        frames_per_segment=args.window, paced=not args.unpaced, observation=observe,
                        period_ns=1_000_000_000 // args.rate, buses=args.buses,
                        invalidate=invalidate,
                        reboot_at=tuple(sorted({i for i in (args.frames // 3, args.frames * 2 // 3)
                                                if 0 < i < args.frames})))
    finally:
        status = writer.close()
    wall = perf_counter() - start
    cpu = process_time() - cpu
    child = resource.getrusage(resource.RUSAGE_CHILDREN)
    scan = {"complete": []} if args.no_file_io else scan_probe_session(args.out)
    actual = hashlib.sha256()
    raw, decoded = 0, 0
    for name in sorted(scan["complete"]):
        recording = mdfreader.Mdf(str(args.out / name))
        values = recording.get_channel_data("Derived")
        decoded += len(values)
        actual.update(values.astype("<f8").tobytes())
        raw += len(recording.get_channel_data("CAN_DataFrame.ID"))
    if args.no_file_io:
        raw, decoded = writer.raw, writer.observations
    latencies = sorted(latencies)
    report = {
        "source_commit": source_commit,
        "frames": raw, "recorded_outputs": 0 if args.no_file_io else decoded,
        "measurements": measured, "target_frames_per_second": args.rate,
        "buses": args.buses, "file_io": not args.no_file_io,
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
        "measurement_matches_independent_mdf": None if args.no_file_io else expected.digest() == actual.digest(),
    }
    (args.out / "host_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if (status["status"] != "COMPLETE" or decoded != measured or raw != args.frames or
            report["measurement_matches_independent_mdf"] is False or
            any(errors for kind, errors in scan.items() if kind != "complete")):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
