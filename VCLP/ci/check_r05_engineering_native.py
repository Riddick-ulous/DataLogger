"""End-to-end opt-in native Engineering recording with a stalled display."""
import argparse
import hashlib
import json
from pathlib import Path
from shlex import quote
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

from mdfreader import Mdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.catalog.catalog import Catalog
from services.mdf.native_calibration import resolve_calibration
from services.mdf.session_probe import scan_probe_session

SIGNAL = str(UUID(int=2))


def run(binary, root):
    initial = hashlib.sha256((ROOT / "build/host/generated_virtual_bindings.dataset.json").read_bytes()).hexdigest()
    tx = str(UUID(int=4242))
    start = dict(command="record-start", path=str(root / "native"), backend="native",
                 objects=[SIGNAL], interval_ns=0)

    def cli(requests, editable, *, writer=binary, journal="journal"):
        argv = [sys.executable, "-m", "engineering.cli", "--journal", str(root / journal),
                "--native-writer", writer]
        if editable:
            argv.append("--editable")
        result = subprocess.run(argv, cwd=ROOT, input="\n".join(map(json.dumps, requests)),
                                text=True, capture_output=True, check=True, timeout=20)
        return [json.loads(line) for line in result.stdout.splitlines()]

    assert "error" in cli([start], False)[0]
    requests = [start, {"command": "frame"}, {"command": "measure"},
                dict(command="cell", tx=tx, base=initial, object=str(UUID(int=5)),
                     coordinates=[1, 1], value=8.),
                dict(command="prepare", tx=tx), dict(command="activate", tx=tx),
                *([{"command": "frame"}] * 24), {"command": "record-status"},
                {"command": "measure"}, {"command": "record-stop"}]
    replies = cli(requests, True)
    assert all("result" in reply for reply in replies), replies
    assert replies[2]["result"]["samples"][0][1] == 5
    status, display, stopped = [reply["result"] for reply in replies[-3:]]
    assert status["values"] == 25 and status["lost"] == 0, status
    assert display["dropped"] == 8 and stopped["status"] == "COMPLETE", (display, stopped)
    path = root / "native"
    segment = scan_probe_session(path)["complete"]
    assert segment == ["segment_000000.mf4"], segment
    data = Mdf(str(path / segment[0]))
    assert data.get_channel_data("Signal.Value1").tolist() == [5.] + [7.] * 24
    assert data.get_channel_data("Signal.Value1.RevisionRef").tolist() == [1] + [2] * 24
    assert data.get_channel_data("Signal.Value1.Commit").tolist() == list(range(1, 26))
    plan_raw = (path / "capture-plan.json").read_bytes()
    manifest = json.loads((path / "manifest.json").read_bytes())
    assert manifest["plan_sha256"] == hashlib.sha256(plan_raw).hexdigest()
    plan = json.loads(plan_raw)
    for digest in plan["revision_references"]:
        assert hashlib.sha256((path / f"dataset-{digest}.json").read_bytes()).hexdigest() == digest
    from asammdf import MDF
    with MDF(path / "calibration-events.mf4") as event_recording:
        raw = event_recording.get("System.Event.RecordV1", raw=True).samples
        stamps = event_recording.get("CaptureNs", raw=True).samples
        assert [bytes(row) for row in raw] == [bytes.fromhex(item["record_v1"])
                                                for item in plan["calibration_events"]]
        assert stamps.tolist() == [item["time_ns"] for item in plan["calibration_events"]]
    assert plan["revision_references"][initial] == 1 and len(plan["calibration_events"]) >= 3
    catalog = Catalog.load((ROOT / "build/host/generated_virtual_bindings.catalog.json").read_bytes(), 3)
    revisions, checkpoints = resolve_calibration(path, segment[0], catalog)
    assert revisions[1].identity == initial and revisions[2].identity == checkpoints[-1][1]
    (path / f"dataset-{initial}.json").write_bytes(b"corrupt")
    try:
        resolve_calibration(path, segment[0], catalog)
    except ValueError:
        pass
    else:
        raise AssertionError("corrupted dataset artifact was accepted")
    expired = cli([dict(start, path=str(root / "expired"), lease_ns=2,
                        interval_ns=2), {"command": "frame"}, {"command": "record-status"}], True)
    assert expired[-1]["result"]["status"] == "INCOMPLETE", expired
    renewed = cli([dict(start, path=str(root / "renewed"), lease_ns=2),
                   {"command": "record-renew", "lease_ns": 10},
                   {"command": "frame"}, {"command": "record-stop"}], True)
    assert renewed[1]["result"]["expires_ns"] == 12
    assert renewed[-1]["result"]["status"] == "COMPLETE", renewed
    stalled = root / "slow-writer.sh"
    stalled.write_text(f'#!/bin/sh\nsleep 2\nexec {quote(str(binary))} "$@"\n')
    stalled.chmod(0o700)
    extra = root / "saturated"
    crowded = cli([dict(start, path=str(extra)), *([{"command": "frame"}] * 240),
                   dict(command="cell", tx=tx, base=initial, object=str(UUID(int=5)),
                        coordinates=[1, 1], value=8.),
                   dict(command="prepare", tx=tx), dict(command="activate", tx=tx),
                   {"command": "record-stop"}], True, writer=stalled, journal="slow-journal")
    assert all("result" in reply for reply in crowded), crowded[-5:]
    terminal = crowded[-1]["result"]
    assert terminal["status"] == "INCOMPLETE" and terminal["lost"] > 0, terminal
    assert terminal["values"] + terminal["lost"] == 240, terminal
    assert not (extra / "manifest.json").exists()
    saturated_plan = json.loads((extra / "capture-plan.json").read_bytes())
    # No release follows activation. Its audit and checkpoint are still
    # durable even though the independent user FIFO exhausted its capacity.
    assert len(saturated_plan["calibration_events"]) >= 3
    assert len(saturated_plan["revision_references"]) == 2
    with MDF(extra / "calibration-events.mf4") as event_recording:
        assert len(event_recording.get("System.Event.RecordV1", raw=True).samples) == len(
            saturated_plan["calibration_events"])

    checkpoint_only = root / "activation-only"
    activation = cli([dict(start, path=str(checkpoint_only)), {"command": "frame"},
                      dict(command="cell", tx=tx, base=initial, object=str(UUID(int=5)),
                           coordinates=[1, 1], value=8.),
                      dict(command="prepare", tx=tx), dict(command="activate", tx=tx),
                      {"command": "record-stop"}], True, journal="checkpoint-journal")
    assert activation[-1]["result"]["status"] == "COMPLETE", activation
    from core.datasets.revision import checkpoints_from_events
    checkpoint_plan = json.loads((checkpoint_only / "capture-plan.json").read_bytes())
    checkpoints = checkpoints_from_events(bytes.fromhex(item["record_v1"])
                                          for item in checkpoint_plan["calibration_events"])
    values = Mdf(str(checkpoint_only / "segment_000000.mf4"))
    assert values.get_channel_data("Signal.Value1").tolist() == [5.]
    assert [digest for _, digest in checkpoints] == [
        digest for digest, _ in sorted(checkpoint_plan["revision_references"].items(), key=lambda item: item[1])]
    reserved = root / "event-capacity"
    exhausted = cli([dict(start, path=str(reserved), event_capacity=1), {"command": "frame"},
                     dict(command="cell", tx=tx, base=initial, object=str(UUID(int=5)),
                          coordinates=[1, 1], value=8.),
                     dict(command="prepare", tx=tx), dict(command="activate", tx=tx),
                     {"command": "status"}, {"command": "record-status"}, {"command": "record-stop"}],
                    True, journal="event-capacity-journal")
    assert exhausted[-4]["error"] == "mandatory calibration event reservation exhausted", exhausted
    assert exhausted[-3]["result"]["active_revision"] == initial
    assert exhausted[-2]["result"]["status"] == "INCOMPLETE"
    assert exhausted[-1]["result"]["mandatory_event_reservation_exhausted"]
    assert not (reserved / "manifest.json").exists()
    paced = cli([dict(start, path=str(root / "paced"), interval_ns=2),
                 *([{"command": "frame"}] * 6), {"command": "record-stop"}], True)
    assert paced[-1]["result"]["values"] == 3 and paced[-1]["result"]["lost"] == 0, paced
    return {"event_reservation_exhaustion": exhausted[-1]["result"], "saturation": terminal, "interval_values": paced[-1]["result"]["values"],
            "saturation_calibration_events": len(saturated_plan["calibration_events"]),
            "activation_without_publication_checkpoints": len(checkpoints),
            "recorded": status["values"], "lost": status["lost"], "display_dropped": display["dropped"],
            "revision_artifacts": len(plan["revision_references"]),
            "calibration_events": len(plan["calibration_events"]), "expired": expired[-1]["result"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        print(json.dumps(run(args.binary.resolve(strict=True), Path(directory)), indent=2))
