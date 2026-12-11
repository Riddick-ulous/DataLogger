"""Read and resolve native Engineering segments before recording stops."""
import argparse
import hashlib
import json
from pathlib import Path
from shlex import quote
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import UUID

from mdfreader import Mdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.catalog.catalog import Catalog
from services.mdf.native_calibration import resolve_calibration
from services.mdf.session_probe import scan_probe_session


def run(binary, directory, *, fail_events=False):
    directory.mkdir()
    root = directory / "recording"
    catalog = Catalog.load((ROOT / "build/host/generated_virtual_bindings.catalog.json").read_bytes(), 3)
    initial = hashlib.sha256((ROOT / "build/host/generated_virtual_bindings.dataset.json").read_bytes()).hexdigest()
    tx = str(UUID(int=4242))
    with subprocess.Popen([sys.executable, "-m", "engineering.cli", "--editable",
                           "--journal", directory / "journal", "--native-writer", binary],
                          cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as host:
        def call(command, **kwargs):
            host.stdin.write(json.dumps({"command": command, **kwargs}) + "\n")
            host.stdin.flush()
            result = json.loads(host.stdout.readline())
            assert "result" in result, result
            return result["result"]

        call("record-start", path=str(root), backend="native", objects=[str(UUID(int=2))], segment_rows=2)
        call("frame")
        call("frame")
        deadline = monotonic() + 5
        while monotonic() < deadline:
            status = call("record-status")
            if status["committed_segments"]:
                break
            sleep(.01)
        assert status["status"] == "OPEN" and status["committed_segments"] == 1, status
        first = "segment_000000.mf4"
        assert scan_probe_session(root)["complete"] == [first]
        assert Mdf(str(root / first)).get_channel_data("Signal.Value1").tolist() == [5., 5.]
        references, checkpoints = resolve_calibration(root, first, catalog)
        assert references[1].identity == initial and len(checkpoints) == 1

        call("cell", tx=tx, base=initial, object=str(UUID(int=5)), coordinates=[1, 1], value=8.)
        call("prepare", tx=tx)
        call("activate", tx=tx)
        for _ in range(2):
            call("frame")
        edited = call("status")["active_revision"]
        restored = str(UUID(int=4243))
        call("cell", tx=restored, base=edited, object=str(UUID(int=5)), coordinates=[1, 1], value=0.)
        call("prepare", tx=restored)
        call("activate", tx=restored)
        assert call("status")["active_revision"] == initial
        call("frame")
        done = call("record-stop")
        if fail_events:
            assert done["status"] == "INCOMPLETE" and "mandatory_writer_error" in done, done
            assert first in scan_probe_session(root)["complete"]
            assert resolve_calibration(root, first, catalog)[0][1].identity == initial
            host.stdin.close()
            assert host.wait(timeout=5) == 0
            return {"status": done["status"], "prior_segment_verified": first,
                    "event_mdf_published": (root / "calibration-events.mf4").exists()}
        assert done["status"] == "COMPLETE" and done["committed_segments"] == 3, done
        host.stdin.close()
        assert host.wait(timeout=5) == 0
    values, revisions = [], []
    names = scan_probe_session(root)["complete"]
    for name in names:
        refs, _ = resolve_calibration(root, name, catalog)
        recording = Mdf(str(root / name))
        values.extend(recording.get_channel_data("Signal.Value1").tolist())
        revisions.extend(refs[int(ref)].identity for ref in recording.get_channel_data("Signal.Value1.RevisionRef"))
    assert values == [5., 5., 7., 7., 5.] and revisions[:2] == [initial, initial]
    assert len(set(revisions[2:4])) == 1 and revisions[2] != initial and revisions[-1] == initial
    anchor = root / "segment_000001.plan.json"
    anchor.write_text("{}")
    scan = scan_probe_session(root)
    assert scan["complete"] == [first, "segment_000002.mf4"]
    assert scan["checksum_mismatch"] == ["segment_000001.mf4"]
    return {"verified_values": len(values), "committed_segments": len(names), "read_while_open": first,
            "restored_initial_revision": revisions[-1] == initial,
            "corrupted_segment_plan_rejected": scan["checksum_mismatch"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        binary = args.binary.resolve(strict=True)
        wrapper = root / "failed-events.sh"
        wrapper.write_text(f'#!/bin/sh\ncase "$1" in *calibration-events.open.mf4) exit 31;; esac\n'
                           f'exec {quote(str(binary))} "$@"\n')
        wrapper.chmod(0o700)
        print(json.dumps({"rotation": run(binary, root / "success"),
                          "mandatory_writer_failure": run(wrapper, root / "failure", fail_events=True)},
                         indent=2))
