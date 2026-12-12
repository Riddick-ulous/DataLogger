"""Verify configurable mixed-width native recording from the Engineering Catalog."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

from mdfreader import Mdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services.mdf.session_probe import scan_probe_session


def run(binary, folder):
    target = folder / "recording"
    selection = [str(UUID(int=n)) for n in (16, 2, *range(6, 16))]
    start = dict(command="record-start", backend="native", path=str(target), objects=selection)
    requests = [dict(start, objects=[selection[0]] * 2), dict(start, objects=[str(UUID(int=3))]),
                start, *[{"command": "frame"}] * 19, {"command": "measure"}, {"command": "record-stop"}]
    result = subprocess.run([sys.executable, "-m", "engineering.cli", "--editable",
                             "--journal", folder / "journal", "--native-writer", binary],
                            cwd=ROOT, text=True, input="\n".join(map(json.dumps, requests)),
                            stdout=subprocess.PIPE, timeout=20, check=True)
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    assert all("error" in reply for reply in replies[:2]), replies
    assert all("result" in reply for reply in replies[2:]), replies
    assert replies[-2]["result"]["dropped"] == 3
    assert replies[-1]["result"]["lost"] == 0 and replies[-1]["result"]["status"] == "COMPLETE"
    name, = scan_probe_session(target)["complete"]
    data = Mdf(str(target / name))
    plan = json.loads((target / "capture-plan.json").read_bytes())
    assert plan["source"]["objects"] == selection
    types = ("u8", "i8", "u16", "i16", "u32", "i32", "u64", "i64", "f32", "bool", "enum32", "f64")
    for kind in types:
        channel = "Signal.Value1" if kind == "f64" else f"Signal.Sequence.{kind}"
        raw = data.get_channel_data(channel)
        derived = (5,) * 19 if kind == "f64" else tuple((i & 1) if kind == "bool" else i for i in range(1, 20))
        assert raw.tolist() == list(derived), (channel, raw)
        width = 4 if kind == "enum32" else 1 if kind == "bool" else int(kind[1:]) // 8
        representation = "i" if kind == "enum32" else "u" if kind == "bool" else kind[0]
        assert (raw.dtype.kind, raw.dtype.itemsize) == (representation, width)
        for field in ("Commit", "Release", "SourceSeq"):
            assert data.get_channel_data(f"{channel}.{field}").tolist() == list(range(1, 20))
        for field, expected in (("RevisionRef", 1), ("Context", 1), ("Quality", 1), ("Local", 0)):
            assert data.get_channel_data(f"{channel}.{field}").tolist() == [expected] * 19
        assert data.get_channel_data(channel + ".SourceNs").tolist() == list(range(4, 23))
    return {"selected": len(selection), "scalar_types": types, "origin_count": 1,
            "verified_values": len(selection) * 19, "display_dropped": 3,
            "artifact_bytes": (target / name).stat().st_size}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        print(json.dumps(run(args.binary.resolve(strict=True), Path(directory)), indent=2))
