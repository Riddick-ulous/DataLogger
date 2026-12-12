"""Independently verify opt-in native lookup records and diagnostic overload."""
import argparse
import hashlib
import json
from pathlib import Path
from shlex import quote
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

from asammdf import MDF
from mdfreader import Mdf

ROOT = Path(__file__).resolve().parents[1]


def run(binary, folder):
    initial = hashlib.sha256((ROOT / "build/host/generated_virtual_bindings.dataset.json").read_bytes()).hexdigest()
    tx = str(UUID(int=4205))

    def record(label, writer, kinds, frames, edit=False):
        root = folder / label
        commands = [dict(command="record-start", path=str(root), backend="native",
                         objects=[str(UUID(int=2))], fifo_bytes=16384, diagnostics=kinds),
                    {"command": "frame"}]
        if edit:
            commands += [dict(command="cell", tx=tx, base=initial, object=str(UUID(int=5)),
                              coordinates=[1, 1], value=8.),
                         dict(command="prepare", tx=tx), dict(command="activate", tx=tx)]
        commands.extend([{"command": "frame"}] * (frames - 1))
        commands.append({"command": "record-stop"})
        result = subprocess.run([sys.executable, "-m", "engineering.cli", "--editable",
                                 "--journal", folder / f"{label}.journal", "--native-writer", writer],
                                cwd=ROOT, input="\n".join(map(json.dumps, commands)),
                                text=True, capture_output=True, check=True, timeout=20)
        responses = [json.loads(line) for line in result.stdout.splitlines()]
        assert all("result" in response for response in responses), responses[-4:]
        return root, responses[-1]["result"]

    disabled, status = record("disabled", binary, [], 2)
    assert "lookup_diagnostics" not in status and not list(disabled.glob("D*.mf4"))
    root, normal = record("normal", binary, [3, 4], 2, edit=True)
    data = Mdf(str(root / "segment_000000.mf4"))
    assert data.get_channel_data("Signal.Value1").tolist() == [5., 7.]
    plan = json.loads((root / "capture-plan.json").read_bytes())
    for kind in (3, 4):
        path = root / f"D{kind}.mf4"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == plan["lookup_diagnostics"][f"D{kind}"]["sha256"]
        with MDF(path) as read:
            assert read.get("Release").samples.tolist() == [1, 2]
            assert read.get("Commit").samples.tolist() == [1, 2]
            assert read.get("Ordinal").samples.tolist() == [0, 0]
            assert read.get("Outcome").samples.tolist() == [0, 0]
            assert read.get("Result").samples.tolist() == [0., 2.]
            assert [bytes(row).hex() for row in read.get("Revision", raw=True).samples] == [
                digest for digest, _ in sorted(plan["revision_references"].items(), key=lambda item: item[1])]
            if kind == 4:
                assert read.get("Ty").samples.tolist() == [.5, .5]
                assert read.get("YHigh").samples.tolist() == [1, 1]
    d3, _ = record("only-d3", binary, [3], 2)
    assert (d3 / "D3.mf4").is_file() and not (d3 / "D4.mf4").exists()
    delayed = folder / "delay-d4.sh"
    delayed.write_text(f'#!/bin/sh\ncase "$1" in *D4.open.mf4) sleep 2;; esac\nexec {quote(str(binary))} "$@"\n')
    delayed.chmod(0o700)
    overloaded, saturated = record("saturated", delayed, [4], 90, edit=True)
    diag = saturated["lookup_diagnostics"]["D4"]
    assert diag["lost"] > 0 and diag["records"] + diag["lost"] == 90, diag
    assert saturated["status"] == "COMPLETE" and saturated["values"] == 90
    with MDF(overloaded / "calibration-events.mf4") as read:
        assert len(read.get("System.Event.RecordV1", raw=True).samples) == 5
    return {"normal": normal, "saturated": saturated}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        print(json.dumps(run(args.binary.resolve(strict=True), Path(directory)), indent=2))
