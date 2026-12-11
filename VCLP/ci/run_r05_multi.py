"""Qualify two independently drained Profile A origins in the live host fixture."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
from tempfile import TemporaryFile
from time import perf_counter, sleep

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ci.run_r05_live import verify
from ci.run_r05_shadow import sync_status
from services.mdf.session_probe import commit_segment, scan_probe_session


def run(args, *, segment_stage_hook=None):
    binary = args.binary.resolve(strict=True)
    fixture = ROOT / "build/host/vclp_runtime_capture_fixture"
    args.out.mkdir()
    files = [args.out / f"task-{task}.pending.mf4" for task in (9, 10)]
    contexts = [
        {"layout": "A/0.1", "task": task, "node": 1, "core": core, "domain": 10,
         "generation": 3, "epoch": 0, "boot": "01" + "00" * 15, "revision": None,
         "scalar": "u32", "capture_clock": "dispatch fixture"}
        for core, task in enumerate((9, 10))
    ]
    releases = args.hz * args.seconds
    rows_per_segment = args.hz * args.segment_seconds if args.segment_seconds else 0
    rotation = [str(rows_per_segment)] if rows_per_segment else []
    window = rows_per_segment or releases
    plan = [(origin, first, min(window, releases - first))
            for first in range(0, releases, window) for origin in range(len(contexts))]
    report = {"status": "OPEN", "contexts": contexts, "segment_seconds": args.segment_seconds,
              "segments": [{"file": f"segment_{number:06d}.mf4", "task": 9 + origin,
                            "first_index": index, "releases": count}
                           for number, (origin, index, count) in enumerate(plan)]}
    sync_status(args.out, {key: report[key] for key in ("contexts", "segments", "segment_seconds")},
                name="capture-plan.json")
    plan_sha256 = hashlib.sha256((args.out / "capture-plan.json").read_bytes()).hexdigest()
    sync_status(args.out, report)
    start = perf_counter()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    deadline = start + args.seconds + 30

    committed = {}

    def publish_ready():
        for number, (origin, index, _) in enumerate(plan):
            pending = Path(f"{files[origin]}.{index}.mf4")
            if number not in committed and pending.is_file():
                hook = None if segment_stage_hook is None else lambda stage: segment_stage_hook(number, stage)
                committed[number] = commit_segment(args.out, number, pending.rename,
                                                   plan_sha256=plan_sha256, stage_hook=hook)

    try:
        with ExitStack() as stack:
            logs = stack.enter_context(TemporaryFile())
            read_fd, write_fd = os.pipe()
            second_input = stack.enter_context(os.fdopen(read_fd, "rb"))
            second_output = stack.enter_context(os.fdopen(write_fd, "wb"))

            def launch(*argv, **kwargs):
                child = subprocess.Popen(argv, **kwargs)
                stack.callback(child.wait)
                stack.callback(lambda: child.kill() if child.poll() is None else None)
                return child

            other = launch(binary, files[1], "10", *rotation, stdin=second_input, stdout=subprocess.PIPE)
            second_input.close()
            source = launch(fixture, "--live-recording", str(args.hz), str(args.seconds),
                            str(args.depth), str(write_fd), pass_fds=(write_fd,),
                            stdout=subprocess.PIPE, stderr=logs)
            second_output.close()
            first = launch(binary, files[0], "9", *rotation, stdin=source.stdout, stdout=subprocess.PIPE)
            source.stdout.close()
            if rotation:
                while first.poll() is None or other.poll() is None:
                    if perf_counter() >= deadline:
                        raise TimeoutError("native recorder did not drain before deadline")
                    publish_ready()
                    sleep(0.01)
                publish_ready()
            receipts = [sink.communicate(timeout=max(0, deadline - perf_counter()))[0]
                        for sink in (first, other)]
            report["runtime_exit"] = source.wait(timeout=max(0, deadline - perf_counter()))
            report["writer_exits"] = [first.returncode, other.returncode]
            logs.seek(0)
            diagnostics = logs.read()
            if diagnostics:
                report["runtime"] = json.loads(diagnostics)

        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        report.update(write_and_drain_s=perf_counter() - start,
                      combined_child_cpu_s=usage.ru_utime + usage.ru_stime - before.ru_utime - before.ru_stime,
                      max_child_rss_kib=usage.ru_maxrss)
        if report["runtime_exit"] or any(report["writer_exits"]) or receipts != [f"{releases}\n".encode()] * 2:
            raise RuntimeError("an origin failed or lost commits")
        if not rotation:
            for number, (origin, _, _) in enumerate(plan):
                committed[number] = commit_segment(args.out, number, files[origin].rename,
                                                   plan_sha256=plan_sha256)
        report["live_and_commit_s"] = perf_counter() - start
        verify_start = perf_counter()
        for number, (origin, first_index, count) in enumerate(plan):
            verify(committed[number], args.hz, args.seconds, origin, first_index=first_index, count=count)
        if len(scan_probe_session(args.out)["complete"]) != len(plan):
            raise RuntimeError("committed segments missing or corrupt")
        values = releases * 1024
        report.update(status="COMPLETE", values_verified=values, file_bytes=sum(p.stat().st_size for p in committed.values()),
                      verify_s=perf_counter() - verify_start,
                      nominal_values_per_s=args.hz * 1024,
                      publication_values_per_s=values / report["runtime"]["native_wall_s"],
                      write_values_per_s=values / report["write_and_drain_s"],
                      commit_values_per_s=values / report["live_and_commit_s"],
                      pipe_payload_bytes=releases * 2 * (91 + 512 * 28),
                      mdf_record_bytes=releases * 2 * (60 + 512 * 6),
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
    parser.add_argument("--hz", type=int, default=2000)
    parser.add_argument("--seconds", type=int, default=10)
    parser.add_argument("--depth", type=int, default=512)
    parser.add_argument("--segment-seconds", type=int, choices=(0, 2, 5, 10, 30), default=0,
                        help="rotate native files at the selected release window")
    args = parser.parse_args()
    if not (1 <= args.hz <= 2000 and 1 <= args.seconds <= 60 and
            2 <= args.depth <= 1024 and args.depth & (args.depth - 1) == 0):
        parser.error("invalid host fixture admission profile")
    print(json.dumps(run(args), indent=2))
