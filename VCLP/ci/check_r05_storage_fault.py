"""Inject a short-write fault into the isolated Linux shadow writer."""
import argparse
from pathlib import Path
import resource
import signal
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile

ROOT = Path(__file__).resolve().parents[1]


def limit_child_file_size():
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (400_000, 400_000))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory, TemporaryFile() as spool:
        subprocess.run([ROOT / "build/host/vclp_runtime_capture_fixture", "--paced-fanout",
                        "100", "1"], stdout=spool, check=True)
        spool.seek(0)
        pending = Path(directory) / "failed.open.mf4"
        result = subprocess.run([args.binary.resolve(), pending, "9"], stdin=spool,
                                stderr=subprocess.PIPE, text=True, preexec_fn=limit_child_file_size,
                                restore_signals=False)
        if (result.returncode <= 0 or "INCOMPLETE" not in result.stderr
                or pending.stat().st_size != 400_000):
            raise SystemExit(f"Storage fault was not reported as incomplete: {result}")
    print("PASS: file-size limit reached, pending segment explicitly incomplete")
