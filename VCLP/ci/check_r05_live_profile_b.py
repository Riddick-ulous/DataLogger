"""Verify Profile B sample-and-hold from two live native Capture origins."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile

from mdfreader import Mdf
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.catalog.catalog import Catalog
from services.mdf.native.profile_b import compile_group


def run(binary, out):
    hz, seconds, interval = 100, 2, 4
    descriptors = [
        {"object_id": f"00000000-0000-0000-0000-00000000000{i}", "name": name, "kind": "signal",
         "source_key": f"fixture:{i}", "owner": f"task:{8 + i}", "unit": "1",
         "dimension": "dimensionless", "capabilities": ["loggable"], "type": {"kind": "u32"}}
        for i, name in enumerate(("Fast", "Slow"), 1)
    ]
    catalog = Catalog(descriptors, {"1": "dimensionless"}, 3)
    plan = compile_group(catalog, [catalog.handle(obj["object_id"]) for obj in descriptors])
    layout = out / "capture.tsv"
    layout.write_text(plan.writer_layout())
    path = out / "live.mf4"
    source_binary = ROOT / "build/host/vclp_runtime_capture_fixture"
    read, write = os.pipe()
    with os.fdopen(read, "rb") as slow, os.fdopen(write, "wb") as producer, TemporaryFile() as logs:
        with subprocess.Popen([source_binary, "--live-recording", str(hz), str(seconds), "32",
                               str(write), str(interval)], pass_fds=(write,),
                              stdout=subprocess.PIPE, stderr=logs) as source:
            producer.close()
            try:
                subprocess.run([binary, path, layout, str(read), str(hz),
                                str(hz * seconds), str(interval)], stdin=source.stdout,
                               pass_fds=(read,), check=True, timeout=15)
                source.stdout.close()
                slow.close()
                if source.wait(timeout=5) != 0:
                    raise RuntimeError("native periodic Capture lost observations")
            finally:
                if source.poll() is None:
                    source.kill()
            logs.seek(0)
            runtime = json.load(logs)
    recording = Mdf(str(path))
    ticks = np.arange(hz * seconds, dtype=np.uint64)
    time = ticks * 1_000_000_000 // hz
    np.testing.assert_array_equal(recording.get_channel_data("CaptureNs"), time)
    np.testing.assert_array_equal(recording.get_channel_data("time"), time / 1e9)
    for origin, name in enumerate(("Fast", "Slow")):
        cadence = interval if origin else 1
        updates = ticks // cadence
        source_tick = updates * cadence
        source_ns = source_tick * 1_000_000_000 // hz
        expected = {"": 2 + source_tick + origin * 512, ".Context": origin + 1,
                    ".SourceSeq": 2 * (source_tick + 1) + origin, ".SourceNs": source_ns,
                    ".DispatchNs": source_ns, ".Commit": updates + 1, ".Release": updates + 1,
                    ".RevisionRef": 0, ".LostBefore": 0, ".Quality": 1,
                    ".Local": ticks % cadence != 0}
        for suffix, values in expected.items():
            np.testing.assert_array_equal(recording.get_channel_data(name + suffix), values,
                                          err_msg=name + suffix)
    return {"rows": hz * seconds, "fresh_values": hz * seconds + hz * seconds // interval,
            "held_values": hz * seconds * (interval - 1) // interval, "file_bytes": path.stat().st_size,
            "bytes_per_value": path.stat().st_size / (2 * hz * seconds),
            "record_bytes": plan.record_bytes, "catalog_sha256": catalog.sha256, "runtime": runtime}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        print(json.dumps(run(args.binary.resolve(strict=True), Path(directory)), indent=2))
