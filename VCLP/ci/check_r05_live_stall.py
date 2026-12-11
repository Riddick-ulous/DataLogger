"""Hold the experimental writer until the live runtime finishes publishing."""
import argparse
import json
from pathlib import Path
from shlex import quote
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        delayed = root / "writer.sh"
        delayed.write_text(f'#!/bin/sh\nsleep 2\nexec {quote(str(args.binary.resolve()))} "$@"\n')
        delayed.chmod(0o700)
        out = root / "recording"
        result = subprocess.run([sys.executable, ROOT / "ci/run_r05_live.py", delayed, out,
                                 "--hz", "200", "--seconds", "1", "--depth", "2"],
                                capture_output=True, timeout=10)
        state = json.loads((out / "shadow.json").read_bytes())
        runtime = state["runtime"]
        assert result.returncode and state["status"] == "INCOMPLETE", state
        assert state["writer_exit"] == 0 and state["runtime_exit"] != 0, state
        assert runtime["values_published"] == 204800, state
        assert 0 < runtime["terminal_recording_loss"] == runtime["capture_rejected"], state
        assert not (out / "manifest.json").exists(), state
        assert (out / "segment_000000.open.mf4").is_file(), state
        print(json.dumps(state, indent=2))
