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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ci.inspect_r05_recording import inspect
from ci.run_r05_live import verify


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
            os.killpg(live.pid, signal.SIGKILL)
            live.wait(timeout=5)
    recovered = inspect(root, stopped=True)
    assert recovered["status"] == "INCOMPLETE", recovered
    assert len(recovered["verified_segments"]) >= 2 and recovered["unverified_ranges"], recovered
    assert all(item["first_index"] >= 60 for item in recovered["unverified_ranges"]), recovered
    return recovered


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        result = run(args.binary.resolve(strict=True), Path(directory) / "session")
        print(json.dumps(result, indent=2))
