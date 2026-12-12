"""Verify bounded MLSD records emitted by the actual Virtual ECU ingress."""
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
sys.path.insert(0, str(ROOT))
from services.mdf.session_probe import scan_probe_session


def run(writer, can, folder):
    lengths = [0, 8, 64, 64]
    vectors = [bytes((bus * 47 + index * 19) % 256 for index in range(length))
               for bus, length in enumerate(lengths)]
    stimulus = [dict(command="can-frame", bus=bus, id=289 + bus, dlc=dlc, flags=flags,
                     payload=payload.hex())
                for bus, (dlc, flags, payload) in enumerate(zip([0, 8, 15, 15], [0, 2, 12, 31], vectors))]

    def record(name, can_binary, frames, after=()):
        out = folder / name
        requests = [dict(command="record-start", path=str(out), backend="native",
                         objects=[str(UUID(int=2)), str(UUID(int=17))], raw_can=True),
                    {"command": "frame"}, *frames, *after, {"command": "frame"}, {"command": "record-stop"}]
        result = subprocess.run([sys.executable, "-m", "engineering.cli", "--editable",
                                 "--journal", folder / f"{name}.journal", "--native-writer", writer,
                                 "--native-can-writer", can_binary],
                                cwd=ROOT, input="\n".join(map(json.dumps, requests)),
                                text=True, capture_output=True, check=True, timeout=20)
        responses = [json.loads(line) for line in result.stdout.splitlines()]
        assert all("result" in response for response in responses), responses[-6:]
        return out, responses[-1]["result"]

    initial = hashlib.sha256((ROOT / "build/host/generated_virtual_bindings.dataset.json").read_bytes()).hexdigest()
    tx = str(UUID(int=8462))
    changes = [dict(command="cell", tx=tx, base=initial, object=str(UUID(int=5)),
                    coordinates=[1, 1], value=8.),
               dict(command="prepare", tx=tx), dict(command="activate", tx=tx)]
    out, status = record("normal", can, stimulus, changes)
    assert status["status"] == "COMPLETE" and status["raw_can"]["records"] == 6, status
    plan = json.loads((out / "capture-plan.json").read_bytes())
    from core.diagnostics.core_samples import core_samples
    profiles = core_samples({}, 0)
    core_plan = plan["system_core"]
    assert len(profiles) == len(core_plan["channels"]) == 76
    core_path = out / "system-core.mf4"
    assert hashlib.sha256(core_path.read_bytes()).hexdigest() == core_plan["sha256"]
    core_data = Mdf(str(core_path))
    for channel, descriptor in zip(profiles, core_plan["channels"], strict=True):
        assert descriptor == {"name": channel.name, "uuid": channel.uuid,
                              "unit": channel.unit, "type": channel.kind}
        present = channel.name in {"System.Logging.Dropped", "System.Logging.Committed", *(f"System.Can.{i}.Rx" for i in range(4))}
        assert core_data.get_channel_data(channel.name + ".Quality").tolist() == [int(present)]
        assert core_data.get_channel_data(channel.name + ".SourceNs").tolist() == [2 if present else 0]
    assert core_data.get_channel_data("System.Can.0.Rx").tolist() == [1]
    raw_path = out / "raw-can.mf4"
    assert hashlib.sha256(raw_path.read_bytes()).hexdigest() == plan["raw_can"]["sha256"]
    segment, = scan_probe_session(out)["complete"]
    recorded = Mdf(str(out / segment))
    assert recorded.get_channel_data("Signal.Value1").tolist() == [5., 7.]
    assert recorded.get_channel_data("Signal.Value1.RevisionRef").tolist() == [1, 2]
    assert recorded.get_channel_data("Signal.SlowSequence").tolist() == [1, 1]
    assert recorded.get_channel_data("Signal.SlowSequence.Local").tolist() == [0, 1]
    assert recorded.get_channel_data("Signal.SlowSequence.Context").tolist() == [2, 2]
    with MDF(out / "calibration-events.mf4") as mdf:
        assert len(mdf.get("System.Event.RecordV1", raw=True).samples) == 5
    with MDF(raw_path) as mdf:
        for name, expected in {
            "BusChannel": [0, 0, 1, 2, 3, 0], "ID": [0x321, 289, 290, 291, 292, 0x321],
            "IDE": [0, 0, 0, 0, 1, 0], "DLC": [8, 0, 8, 15, 15, 8],
            "DataLength": [8, *lengths, 8], "Dir": [0, 0, 1, 0, 1, 0],
            "EDL": [0, 0, 0, 1, 1, 0], "BRS": [0, 0, 0, 1, 1, 0], "ESI": [0, 0, 0, 0, 1, 0],
        }.items():
            assert mdf.get("CAN_DataFrame." + name, raw=name != "DataLength").samples.tolist() == expected, name
        payload = mdf.get("CAN_DataFrame.DataBytes", raw=True).samples
        assert [bytes(row[:length]) for row, length in zip(payload[1:-1], lengths, strict=True)] == vectors
        for name, expected in {"SourceNs": [*range(2, 7), 10], "ReceiveNs": [*range(2, 7), 10],
                               "Sequence": list(range(1, 7)), "Epoch": [0] * 6, "Quality": [1] * 6, "LostBefore": [0] * 6}.items():
            assert mdf.get(name).samples.tolist() == expected, name
        for name, offset in (("Boot0", 0), ("Boot8", 8)):
            value = int.from_bytes(bytes.fromhex(plan["source"]["boot"])[offset:offset+8], "little")
            assert mdf.get(name).samples.tolist() == [value] * 6, name
    other = Mdf(str(raw_path), convert_after_read=False)
    assert other.get_channel_data("CAN_DataFrame.ID", raw_data=True).tolist() == [0x321, 289, 290, 291, 292, 0x321]
    delayed = folder / "delay.sh"
    delayed.write_text(f'#!/bin/sh\nsleep 2\nexec {quote(str(can))} "$@"\n')
    delayed.chmod(0o700)
    out, saturated = record("saturated", delayed, stimulus * 30)
    assert saturated["status"] == "INCOMPLETE" and saturated["values"] == 2, saturated
    records, lost = (saturated["raw_can"][key] for key in ("records", "lost"))
    assert records + lost == 122 and lost == saturated["raw_can"]["terminal_loss"] > 0 and not (out / "manifest.json").exists(), saturated
    with MDF(out / "raw-can.mf4") as mdf:
        assert mdf.get("Sequence").samples.tolist() == list(range(1, records + 1))
    return {"normal": status, "saturated": saturated, "core_channels_verified": len(profiles),
            "verified_calibrated_values": [5, 7],
            "authoritative_core_providers_verified": 6}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("writer", type=Path)
    parser.add_argument("can_writer", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        print(json.dumps(run(args.writer.resolve(), args.can_writer.resolve(), Path(directory)), indent=2))
