"""Run and independently verify opt-in live native recording on the host."""
import argparse
import hashlib
import json
import os
import resource
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile
from time import perf_counter

import numpy as np
from mdfreader import Mdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ci.run_r05_shadow import sync_status
from services.mdf.session_probe import commit_segment, scan_probe_session


def verify(path, hz, seconds, origin=0, *, first_index=0, count=None, channels=512, source_stride=2):
    start = perf_counter()
    recording = Mdf(str(path))
    initialization = perf_counter() - start
    count = hz * seconds if count is None else count
    seq = np.arange(first_index + 1, first_index + count + 1, dtype=np.uint64)
    ns = (seq - 1) * 1_000_000_000 // hz
    for name, expected in {
        "CaptureNs": ns, "DispatchNs": ns, "SourceNs": ns,
        "Release": seq, "Commit": seq, "SourceSeq": source_stride * seq + origin,
        "RevisionRef": np.zeros_like(seq), "LostBefore": np.zeros_like(seq),
    }.items():
        np.testing.assert_array_equal(recording.get_channel_data(name), expected, err_msg=name)
    for slot in range(1 + channels * origin, 1 + channels * (origin + 1)):
        name = f"Fanout.{slot}"
        np.testing.assert_array_equal(recording.get_channel_data(name), seq + slot, err_msg=name)
        np.testing.assert_array_equal(recording.get_channel_data(name + ".Quality"), 1)
        np.testing.assert_array_equal(recording.get_channel_data(name + ".Local"), 0)
    return initialization


def run(args):
    binary = args.binary.resolve(strict=True)
    fixture = ROOT / "build/host/vclp_runtime_capture_fixture"
    if not os.access(binary, os.X_OK) or not os.access(fixture, os.X_OK):
        raise ValueError("build both the native recorder and host fixture first")
    args.out.mkdir(exist_ok=False)
    context = {"layout": "A/0.1", "task": 9, "node": 1, "core": 0, "domain": 10,
               "generation": 3, "epoch": 0, "boot": "01" + "00" * 15, "revision": None,
               "scalar": "u32", "capture_clock": "dispatch fixture"}
    report = {"status": "OPEN", "context": context}
    sync_status(args.out, report)

    def write(path):
        start = perf_counter()
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        with TemporaryFile() as logs, subprocess.Popen(
                [fixture, "--live-recording",
                 str(args.hz), str(args.seconds), str(args.depth)],
                stdout=subprocess.PIPE, stderr=logs) as source:
            try:
                with subprocess.Popen([binary, path, "9"], stdin=source.stdout,
                                      stdout=subprocess.PIPE, text=True) as sink:
                    source.stdout.close()
                    try:
                        receipt, _ = sink.communicate(timeout=args.seconds + 30)
                    except subprocess.TimeoutExpired:
                        sink.kill()
                        sink.communicate()
                        raise
                    report["writer_exit"] = sink.returncode
            finally:
                source.stdout.close()
                report["runtime_exit"] = source.wait()
                logs.seek(0)
                diagnostics = logs.read()
                if diagnostics:
                    report["runtime"] = json.loads(diagnostics)
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        report["combined_child_cpu_s"] = usage.ru_utime + usage.ru_stime - before.ru_utime - before.ru_stime
        report["max_child_rss_kib"] = usage.ru_maxrss  # Linux units, max of these two children
        if report["runtime_exit"] or report["writer_exit"]:
            raise RuntimeError("live recording lost data or failed to write")
        if int(receipt) != args.hz * args.seconds:
            raise RuntimeError("retained release count differs from the admitted profile")
        report["write_and_drain_s"] = perf_counter() - start

    try:
        start = perf_counter()
        path = commit_segment(args.out, 0, write)
        report["live_and_commit_s"] = perf_counter() - start
        verify(path, args.hz, args.seconds)
        if len(scan_probe_session(args.out)["complete"]) != 1:
            raise RuntimeError("invalid committed segment")
        report.update(status="COMPLETE", values_verified=args.hz * args.seconds * 512,
                      pipe_payload_bytes=args.hz * args.seconds * (91 + 512 * 28),
                      mdf_record_bytes=args.hz * args.seconds * (60 + 512 * 6),
                      file_bytes=path.stat().st_size,
                      manifest_sha256=hashlib.sha256((args.out / "manifest.json").read_bytes()).hexdigest())
    except BaseException:
        report["status"] = "INCOMPLETE"
        sync_status(args.out, report)
        raise
    sync_status(args.out, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--hz", type=int, default=200)
    parser.add_argument("--seconds", type=int, default=10)
    parser.add_argument("--depth", type=int, default=64)
    args = parser.parse_args()
    if not (1 <= args.hz <= 2000 and 1 <= args.seconds <= 60 and
            2 <= args.depth <= 1024 and args.depth & (args.depth - 1) == 0):
        parser.error("invalid host fixture admission profile")
    print(json.dumps(run(args), indent=2))
