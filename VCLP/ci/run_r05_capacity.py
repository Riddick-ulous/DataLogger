"""Measure connected acquisition and independent readback for 32,768 user channels."""
import argparse
import json
from pathlib import Path
import resource
import subprocess
import sys
from tempfile import TemporaryFile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ci.run_r05_live import verify
from ci.run_r05_shadow import sync_status
from services.mdf.session_probe import commit_segment, scan_probe_session

CHANNELS = 32768


def run(binary, out, seconds):
    out.mkdir()
    report = {"status": "OPEN", "channels": CHANNELS, "requested_seconds": seconds,
              "context": {"layout": "A/0.1", "task": 9, "node": 1, "core": 0, "domain": 10,
                          "generation": 3, "epoch": 0, "boot": "01" + "00" * 15,
                          "revision": None, "scalar": "u32", "capture_clock": "dispatch fixture"}}
    sync_status(out, report)

    def write(path):
        start = perf_counter()
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        with TemporaryFile() as logs, subprocess.Popen(
                [ROOT / "build/host/vclp_runtime_capture_fixture", "--live-capacity", str(seconds)],
                stdout=subprocess.PIPE, stderr=logs) as source:
            try:
                with subprocess.Popen([binary, path, "9", "0", str(CHANNELS)], stdin=source.stdout,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) as writer:
                    source.stdout.close()
                    try:
                        receipt, diagnostics = writer.communicate(timeout=seconds + 30)
                    except subprocess.TimeoutExpired:
                        writer.kill()
                        writer.communicate()
                        raise
                    report["writer_exit"] = writer.returncode
                    if diagnostics:
                        try:
                            report["writer"] = json.loads(diagnostics)
                        except ValueError:
                            report["writer_error"] = diagnostics.decode(errors="replace").strip()
                report["runtime_exit"] = source.wait(timeout=5)
            finally:
                if source.poll() is None:
                    source.kill()
                logs.seek(0)
                data = logs.read()
                if data:
                    report["runtime"] = json.loads(data)
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        report.update(write_and_drain_s=perf_counter() - start,
                      combined_child_cpu_s=usage.ru_utime + usage.ru_stime - before.ru_utime - before.ru_stime,
                      max_child_rss_kib=usage.ru_maxrss)
        if report["runtime_exit"] or report["writer_exit"] or receipt != f"{seconds}\n".encode():
            raise RuntimeError("capacity recording lost commits or failed")

    try:
        start = perf_counter()
        path = commit_segment(out, 0, write)
        report["commit_s"] = perf_counter() - start
        start = perf_counter()
        report["reader_initialization_s"] = verify(path, 1, seconds, channels=CHANNELS, source_stride=1)
        report["reader_total_s"] = perf_counter() - start
        if scan_probe_session(out)["complete"] != [path.name]:
            raise RuntimeError("committed capacity file failed checksum validation")
        report.update(status="COMPLETE", values_verified=seconds * CHANNELS, file_bytes=path.stat().st_size)
    except BaseException:
        report["status"] = "INCOMPLETE"
        sync_status(out, report)
        raise
    sync_status(out, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--seconds", type=int, choices=range(1, 61), default=60)
    args = parser.parse_args()
    print(json.dumps(run(args.binary.resolve(strict=True), args.out, args.seconds), indent=2))
