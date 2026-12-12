"""Verify repeated System Core recording and rotation on the Virtual ECU clock."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

from asammdf import MDF
from mdfreader import Mdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.diagnostics.core_samples import core_samples
from core.diagnostics.events import RECORD


def run(binary, folder):
    output = folder / "recording"
    commands = [{"command": "record-start", "backend": "native", "path": str(output),
                 "objects": [str(UUID(int=2))], "segment_rows": 32},
                *([{"command": "frame"}] * 65), {"command": "record-stop"}]
    result = subprocess.run([sys.executable, "-m", "engineering.cli", "--editable",
                             "--journal", folder / "journal", "--native-writer", binary,
                             "--tick-step-ns", "1000000000"], cwd=ROOT, text=True,
                            input="\n".join(map(json.dumps, commands)), check=True,
                            stdout=subprocess.PIPE, timeout=20)
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    assert all("result" in reply for reply in replies), replies
    status = replies[-1]["result"]
    assert status["status"] == "COMPLETE" and status["system_core_samples"] == 65, status
    capture_plan = json.loads((output / "capture-plan.json").read_bytes())
    plan = capture_plan["system_core"]
    event_path = output / "logging-events.mf4"
    assert hashlib.sha256(event_path.read_bytes()).hexdigest() == capture_plan["lifecycle_mdf_sha256"]
    with MDF(event_path) as mdf:
        events = [RECORD.unpack(bytes(row))
                  for row in mdf.get("System.Event.RecordV1", raw=True).samples]
    for index, event in enumerate(events):
        assert event[2] == 18 and event[8] == index + 1
        assert event[9].hex() == capture_plan["source"]["boot"]
        assert event[15] == UUID(capture_plan["recording_session_id"]).bytes
    assert [event[7] for event in events] == [10**9, 67 * 10**9]
    assert [event[-3:-1] for event in events] == [(0, 2), (2, 3)]

    assert len(plan["segments"]) == 2, plan
    fields = core_samples({}, 0)
    offset = 0
    committed = []
    for segment in plan["segments"]:
        path = output / segment["name"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == segment["sha256"]
        data = Mdf(str(path))
        timestamps = data.get_channel_data("CaptureNs").tolist()
        n = len(timestamps)
        expected = [i * 10**9 for i in range(offset + 2, offset + n + 2)]
        assert timestamps == expected
        assert data.get_channel_data("System.Can.0.Rx").tolist() == list(range(offset + 1, offset + n + 1))
        for field in fields:
            present = field.name in {"System.Logging.Dropped", "System.Logging.Committed", *(f"System.Can.{i}.Rx" for i in range(4))}
            assert data.get_channel_data(field.name + ".Quality").tolist() == [int(present)] * n
            assert data.get_channel_data(field.name + ".SourceNs").tolist() == (expected if present else [0] * n)
        committed.extend(data.get_channel_data("System.Logging.Committed").tolist())
        offset += n
    assert offset == 65
    assert committed[0] == 0 and committed == sorted(committed)
    return {"core_rows": offset, "core_files": len(plan["segments"]), "channels": len(fields), "verified_logging_transitions": len(events), "status": status}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        print(json.dumps(run(args.binary.resolve(strict=True), Path(directory)), indent=2))
