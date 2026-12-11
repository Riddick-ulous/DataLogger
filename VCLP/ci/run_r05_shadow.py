"""Compare a bounded deterministic Capture replay against the default recorder."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mdfreader import Mdf
import numpy as np
from ci.run_paced_native_mdf import HEADER, VALUE
from services.mdf.committed import Observation, write_committed
from services.mdf.session_probe import _sync_directory, commit_segment, scan_probe_session


def sync_status(root, status, *, name="shadow.json"):
    pending = root / f"{name}.tmp"
    with pending.open("w", encoding="utf-8") as file:
        json.dump(status, file, sort_keys=True)
        file.write(chr(10))
        file.flush()
        os.fsync(file.fileno())
    pending.replace(root / name)
    _sync_directory(root)


def run(binary, root, hz, seconds):
    sync_status(root, {"status": "OPEN"})
    native_root, reference_root = root / "native", root / "reference"
    native_root.mkdir()
    with TemporaryFile() as spool:
        subprocess.run([ROOT / "build/host/vclp_runtime_capture_fixture", "--paced-fanout",
                        str(hz), str(seconds)], stdout=spool, check=True)
        for task in (9, 10):
            context = {"layout": "A/0.1", "task": task, "node": 1, "core": task - 9,
                       "domain": 10, "generation": 3, "epoch": 0, "boot": "01" + "00" * 15,
                       "scalar": "u32", "revision": None, "capture_clock": "dispatch fixture"}
            path = native_root / f"context-{task}.json"
            with path.open("x", encoding="utf-8") as file:
                file.write(json.dumps(context, sort_keys=True))
                file.flush()
                os.fsync(file.fileno())
        _sync_directory(native_root)
        result = []
        for number, task in enumerate((9, 10)):
            rows = []
            spool.seek(0)
            while packet := spool.read(HEADER.size):
                boot, node, core, source_task, domain, release, commit, ns, generation, gap, count, rev, _ = (
                    HEADER.unpack(packet))
                data = spool.read(count * VALUE.size)
                if rev or count != 512 or len(data) != count * VALUE.size:
                    raise ValueError("outside admitted comparison profile")
                if source_task == task:
                    identity = (boot, node, core, task, domain, release, commit, ns, generation, gap)
                    rows.extend(Observation(*identity, *value) for value in VALUE.iter_unpack(data))
            names = {row.slot: f"Fanout.{row.slot}" for row in rows}
            start = perf_counter()
            def native_write(path):
                spool.seek(0)
                subprocess.run([binary, path, str(task)], stdin=spool, check=True, stdout=subprocess.DEVNULL)
            native_file = commit_segment(native_root, number, native_write)
            native_s = perf_counter() - start
            start = perf_counter()
            reference_file = commit_segment(reference_root, number, lambda path: write_committed(
                path, rows, names, group_channels=32))
            reference_s = perf_counter() - start
            native, ref = Mdf(str(native_file)), Mdf(str(reference_file))
            fields = {"SourceNs": "SourceNs", "DispatchNs": "DispatchNs", "CaptureNs": "DispatchNs",
                      "Commit": "Commit", "Release": "Release", "SourceSeq": "SourceSeq",
                      "LostBefore": "CaptureDroppedBefore"}
            context_fields = {"Node": 1, "Core": task - 9, "Task": task, "Domain": 10, "Generation": 3,
                              "Epoch": 0, "Type": 5, "Boot0": 1 << 56, "Boot8": 0}
            if len(names) != 512 or len(rows) != hz * seconds * 512:
                raise ValueError("capture replay count mismatch")
            for name in names.values():
                for suffix in ("", ".Quality"):
                    assert np.array_equal(native.get_channel_data(name + suffix),
                                          ref.get_channel_data(name + suffix)), (name, suffix)
                for actual, expected in fields.items():
                    assert np.array_equal(native.get_channel_data(actual),
                                          ref.get_channel_data(f"{name}.{expected}")), (name, expected)
                for field, value in context_fields.items():
                    assert np.all(ref.get_channel_data(f"{name}.{field}") == value), (name, field)
                assert np.all(native.get_channel_data(f"{name}.Local") == 0)
            assert np.all(native.get_channel_data("RevisionRef") == 0)
            result.append(dict(task=task, native_s=native_s, reference_s=reference_s,
                               native_bytes=native_file.stat().st_size,
                               reference_bytes=reference_file.stat().st_size, values=len(rows),
                               context_sha256=hashlib.sha256(
                                   (native_root / f"context-{task}.json").read_bytes()).hexdigest()))
    assert len(scan_probe_session(native_root)["complete"]) == 2
    assert len(scan_probe_session(reference_root)["complete"]) == 2
    sync_status(root, {"status": "COMPLETE", "segments": result,
                       "native_manifest_sha256": hashlib.sha256(
                           (native_root / "manifest.json").read_bytes()).hexdigest()})
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--hz", type=int, default=20)
    parser.add_argument("--seconds", type=int, default=1)
    args = parser.parse_args()
    if not (1 <= args.hz <= 100 and 1 <= args.seconds <= 2):
        parser.error("comparison profile exceeds admitted replay limits")
    args.out.mkdir(exist_ok=False)
    try:
        result = run(args.binary.resolve(), args.out, args.hz, args.seconds)
    except Exception:
        if (args.out / "shadow.json").is_file() and json.loads(
                (args.out / "shadow.json").read_bytes())["status"] == "OPEN":
            sync_status(args.out, {"status": "INCOMPLETE"})
            print("INCOMPLETE: inspect pending segments and manifest", file=sys.stderr)
        raise
    else:
        print(json.dumps(result, indent=2))
