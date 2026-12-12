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


def run(binary, folder, *, mixed=False, profile="B", wide=False):
    folder.mkdir()
    target = folder / "recording"
    selection = [str(UUID(int=n)) for n in (16, 2, *range(6, 16))]
    if mixed:
        selection = [str(UUID(int=n)) for n in (17, 2, 10)]
    if wide:
        selection.extend(str(UUID(int=n)) for n in range(18, 70))
    start = dict(command="record-start", backend="native", path=str(target), objects=selection, fifo_bytes=65536 if wide else 16384, profile=profile)
    invalid = dict(start, objects=[str(UUID(int=2)), str(UUID(int=17))], profile="A")
    requests = [dict(start, objects=[selection[0]] * 2), invalid,
                start, *[{"command": "frame"}] * 19, {"command": "measure"}, {"command": "record-stop"}]
    result = subprocess.run([sys.executable, "-m", "engineering.cli", "--editable",
                             "--journal", folder / "journal", "--native-writer", binary],
                            cwd=ROOT, text=True, input="\n".join(map(json.dumps, requests)),
                            stdout=subprocess.PIPE, timeout=20, check=True)
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    assert all("error" in reply for reply in replies[:2]), replies
    assert all("result" in reply for reply in replies[2:]), replies
    assert replies[-2]["result"]["dropped"] == 3
    assert replies[-1]["result"]["lost"] == 0 and replies[-1]["result"]["status"] == "COMPLETE", replies[-1]
    artifact, = scan_probe_session(target)["complete"]
    data = Mdf(str(target / artifact))
    plan = json.loads((target / "capture-plan.json").read_bytes())
    assert plan["source"]["objects"] == selection
    types = ("u8", "i8", "u16", "i16", "u32", "i32", "u64", "i64", "f32", "bool", "enum32", "f64")
    for kind in (("f64", "u32") if mixed else types):
        channel = "Signal.Value1" if kind == "f64" else f"Signal.Sequence.{kind}"
        raw = data.get_channel_data(channel)
        derived = (5,) * 19 if kind == "f64" else tuple((i & 1) if kind == "bool" else i for i in range(1, 20))
        assert raw.tolist() == list(derived), (channel, raw)
        width = 4 if kind == "enum32" else 1 if kind == "bool" else int(kind[1:]) // 8
        representation = "i" if kind == "enum32" else "u" if kind == "bool" else kind[0]
        assert (raw.dtype.kind, raw.dtype.itemsize) == (representation, width)
        for field in ("Commit", "Release", "SourceSeq"):
            assert data.get_channel_data(f"{channel}.{field}" if profile == "B" else field).tolist() == list(range(1, 20))
        for field, expected in (("Quality", 1), ("Local", 0)):
            assert data.get_channel_data(f"{channel}.{field}").tolist() == [expected] * 19
        assert data.get_channel_data(channel + ".SourceNs" if profile == "B" else "SourceNs").tolist() == list(range(4, 23))
        assert data.get_channel_data(channel + ".RevisionRef" if profile == "B" else "RevisionRef").tolist() == [1] * 19
        if profile == "B":
            assert data.get_channel_data(channel + ".Context").tolist() == [1] * 19
    if wide:
        for i in range(52):
            name = f"Signal.Sequence.Offset{i}"
            assert data.get_channel_data(name).tolist() == [i + seq for seq in range(1, 20)]
            assert data.get_channel_data(name + ".Quality").tolist() == [1] * 19
            assert data.get_channel_data(name + ".Commit").tolist() == list(range(1, 20))
    if mixed:
        name = "Signal.SlowSequence"
        assert data.get_channel_data(name).tolist() == [i if i % 2 else i - 1 for i in range(1, 20)]
        assert data.get_channel_data(name + ".Local").tolist() == [int(i % 2 == 0) for i in range(1, 20)]
        assert data.get_channel_data(name + ".Commit").tolist() == [(i + 1) // 2 for i in range(1, 20)]
        assert data.get_channel_data(name + ".SourceSeq").tolist() == [i if i % 2 else i - 1 for i in range(1, 20)]
        assert data.get_channel_data(name + ".SourceNs").tolist() == [i if i % 2 == 0 else i - 1 for i in range(4, 23)]
        assert data.get_channel_data(name + ".Context").tolist() == [2] * 19
        assert data.get_channel_data(name + ".RevisionRef").tolist() == [0] * 19
        assert plan["contexts"][1]["task"] == 10
    return {"selected": len(selection), "scalar_types": ("f64", "u32") if mixed else types, "origin_count": 2 if mixed else 1,
            "verified_values": len(selection) * 19, "display_dropped": 3,
            "artifact_bytes": (target / artifact).stat().st_size}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        binary = args.binary.resolve(strict=True)
        print(json.dumps({"all_scalar_types": run(binary, Path(directory) / "all"),
                          "two_origins": run(binary, Path(directory) / "mixed", mixed=True),
                          "coherent": run(binary, Path(directory) / "coherent", profile="A"),
                          "wide": run(binary, Path(directory) / "wide", wide=True)}, indent=2))
