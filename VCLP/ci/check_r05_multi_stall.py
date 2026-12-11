"""Verify one stalled origin leaves the other origin's MDF stream complete."""
import argparse
import json
from pathlib import Path
from shlex import quote
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ci.run_r05_live import verify


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        delayed = root / "writer.sh"
        delayed.write_text(f'#!/bin/sh\nif [ "$2" = 10 ]; then sleep 2; fi\n'
                           f'exec {quote(str(args.binary.resolve(strict=True)))} "$@"\n')
        delayed.chmod(0o700)
        out = root / "recording"
        result = subprocess.run([sys.executable, ROOT / "ci/run_r05_multi.py", delayed, out,
                                 "--hz", "50", "--seconds", "1", "--depth", "8"],
                                capture_output=True, timeout=15)
        state = json.loads((out / "shadow.json").read_bytes())
        runtime = state["runtime"]
        assert result.returncode and state["status"] == "INCOMPLETE", state
        assert runtime["origin_exported_commits"][0] == 50, state
        assert runtime["origin_rejected"][0] == 0 < runtime["origin_rejected"][1], state
        assert runtime["origin_queue_high_water"][1] == 8, state
        assert runtime["origin_terminal_loss"] == [0, runtime["origin_rejected"][1]], state
        assert not (out / "manifest.json").exists(), state
        verify(out / "task-9.pending.mf4", 50, 1)
        print(json.dumps(state, indent=2))
