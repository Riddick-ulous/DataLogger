"""Verify every standard MDF channel of an admitted mixed-source B group."""
import argparse
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

from mdfreader import Mdf
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.catalog.catalog import Catalog, Handle
from services.mdf.native.profile_b import compile_group


def run(binary, root):
    cases = (
        ("u8", "B", 255), ("u16", "H", 65535), ("u32", "I", 2**32-1), ("u64", "Q", 2**64-1),
        ("i8", "b", -128), ("i16", "h", -32768), ("i32", "i", -2**31), ("i64", "q", -2**63),
        ("f32", "f", -0.0), ("f64", "d", -3.25), ("bool", "B", 1), ("enum32", "i", -7),
    )
    descriptors = [
        {"object_id": str(UUID(int=index + 1)), "name": f"Signal.{kind}", "kind": "signal",
         "source_key": f"test:{index}", "owner": f"task:{index}", "unit": "1",
         "dimension": "dimensionless", "capabilities": ["loggable"],
         "type": {"kind": kind, "allow_nan": False, "allow_inf": False}}
        for index, (kind, _, _) in enumerate(cases)
    ]
    catalog = Catalog(descriptors, {"1": "dimensionless"}, 3)
    handles = [catalog.handle(obj["object_id"]) for obj in descriptors]
    plan = compile_group(catalog, handles)
    assert plan.record_bytes == 16 + sum(struct.calcsize("<" + fmt) + 50 for _, fmt, _ in cases)
    for invalid in ([handles[0]] * 2, [Handle(2, 0)]):
        try:
            compile_group(catalog, invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid selection admitted")
    layout = root / "group.tsv"
    layout.write_text(plan.writer_layout())
    expected = {}
    payload = bytearray()

    def add(name, fmt, value):
        payload.extend(struct.pack("<" + fmt, value))
        expected.setdefault(name, (fmt, []))[1].append(value)

    for tick in range(3):
        capture = 2**54 + 10 * tick
        add("time", "d", capture / 1e9)
        add("CaptureNs", "Q", capture)
        for index, (kind, fmt, value) in enumerate(cases):
            name = f"Signal.{kind}"
            release = tick if index % 2 == 0 else tick // 2
            # Odd signals repeat their prior provenance on tick 1. Capture
            # time is shared by all fields while exact source time is not.
            add(name, fmt, value)
            for key, code, number in (
                ("Context", "I", index + 12 * (tick == 2)),
                ("SourceSeq", "I", 80 + release),
                ("SourceNs", "Q", capture - tick * 10 + release * 5 - index),
                ("DispatchNs", "Q", 10000 + 4 * release),
                ("Commit", "Q", 700 + release + index),
                ("Release", "Q", 155 + release),
                ("RevisionRef", "I", 90 + release),
                ("LostBefore", "I", 0 if index % 2 else tick),
                ("Quality", "B", index % 4),
                ("Local", "B", int(index % 2 == 1 and tick == 1)),
            ):
                add(f"{name}.{key}", code, number)
    assert len(payload) == 3 * plan.record_bytes
    path = root / "mixed.mf4"
    subprocess.run([binary, path, layout], input=payload, check=True)
    recording = Mdf(str(path))
    for name, (fmt, values) in expected.items():
        actual = recording.get_channel_data(name)
        dtype = np.dtype(fmt.replace("l", "i"))
        assert actual.dtype.kind == dtype.kind and actual.dtype.itemsize == dtype.itemsize, name
        assert np.asarray(actual, dtype=dtype).tobytes() == np.asarray(values, dtype=dtype).tobytes(), name
    result = subprocess.run([binary, root / "truncated.open.mf4", layout], input=payload[:-1],
                            capture_output=True)
    assert result.returncode and b"truncated records" in result.stderr
    print(f"PASS: {len(expected)} channels, 3 independent mixed rows, {plan.record_bytes} bytes/row")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        run(args.binary.resolve(), Path(directory))
