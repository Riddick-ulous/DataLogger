"""Inject host process termination before the manifest commit boundary."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from services.mdf.session_probe import commit_segment, scan_probe_session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as work:
        root = Path(work)

        def terminate_after_creation(pending):
            with subprocess.Popen([args.binary, pending, "128", "128", "5000", "1000",
                                   "4", "64", "16", "250", "0"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
                deadline = monotonic() + 3
                while monotonic() < deadline and (
                        not pending.exists() or pending.stat().st_size <= 64):
                    if child.poll() is not None:
                        raise ValueError("fixture exited before fault trigger")
                    sleep(.005)
                if not pending.exists() or pending.stat().st_size <= 64:
                    child.kill()
                    raise TimeoutError("fixture did not create an initialized file")
                child.kill()
                child.wait()
                raise RuntimeError("fault injected before native finalization")

        try:
            commit_segment(root, 0, terminate_after_creation)
        except RuntimeError as err:
            if str(err) != "fault injected before native finalization":
                raise
        scan = scan_probe_session(root)
        assert not scan["complete"] and scan["open"] == ["segment_000000.open.mf4"], scan
        print(json.dumps({"termination": "SIGKILL before finalization",
                          "manifest_present": (root / "manifest.json").exists(), "scan": scan},
                         indent=2))


if __name__ == "__main__":
    main()
