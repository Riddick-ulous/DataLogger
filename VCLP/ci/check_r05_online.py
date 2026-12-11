"""Read committed native segments during capture and recover after SIGKILL."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ci.inspect_r05_recording import inspect
from ci.run_r05_live import verify
from ci.run_r05_multi import run as record


def run(binary, root):
    with subprocess.Popen([sys.executable, ROOT / "ci/run_r05_multi.py", binary, root,
                           "--hz", "30", "--seconds", "8", "--segment-seconds", "2"],
                          start_new_session=True, stdout=subprocess.DEVNULL) as live:
        try:
            deadline = monotonic() + 6
            while monotonic() < deadline and live.poll() is None:
                if (root / "manifest.json").is_file() and len(inspect(root)["verified_segments"]) >= 2:
                    break
                sleep(.02)
            recording = inspect(root)
            assert live.poll() is None and recording["status"] == "OPEN", recording
            for origin in range(2):
                name = f"segment_{origin:06d}.mf4"
                assert name in recording["verified_segments"], recording
                verify(root / name, 30, 8, origin, count=60)
            assert live.poll() is None
        finally:
            try:
                os.killpg(live.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            live.wait(timeout=5)
    recovered = inspect(root, stopped=True)
    assert recovered["status"] == "INCOMPLETE", recovered
    assert len(recovered["verified_segments"]) >= 2 and recovered["unverified_ranges"], recovered
    assert all(item["first_index"] >= 60 for item in recovered["unverified_ranges"]), recovered
    return recovered


def manifest_fault(binary, root):
    def fail(number, stage):
        if number >= 2 and stage == "after_segment_rename":
            raise RuntimeError("injected failure before manifest publication")

    args = SimpleNamespace(binary=binary, out=root, hz=20, seconds=6, depth=16, segment_seconds=2)
    try:
        record(args, segment_stage_hook=fail)
    except RuntimeError as error:
        if str(error) != "injected failure before manifest publication":
            raise
    else:
        raise AssertionError("manifest fault did not interrupt recording")
    recovered = inspect(root, stopped=True)
    assert recovered["status"] == "INCOMPLETE", recovered
    assert recovered["verified_segments"] == ["segment_000000.mf4", "segment_000001.mf4"], recovered
    assert len(recovered["orphans"]) == 1, recovered
    assert any(gap["file"] == recovered["orphans"][0] for gap in recovered["unverified_ranges"]), recovered
    for origin in range(2):
        verify(root / f"segment_{origin:06d}.mf4", 20, 6, origin, count=40)
    return recovered


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        binary = args.binary.resolve(strict=True)
        root = Path(directory)
        result = {"process_kill": run(binary, root / "killed"),
                  "manifest_fault": manifest_fault(binary, root / "orphan")}
        print(json.dumps(result, indent=2))
