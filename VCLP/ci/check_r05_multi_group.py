"""Verify simultaneous independently paced Engineering recording groups."""
import argparse
from asammdf import MDF
import hashlib
import json
import os
from shlex import quote
import signal
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import UUID

from mdfreader import Mdf

from core.catalog.catalog import Catalog
from services.mdf.native_calibration import resolve_calibration
from services.mdf.session_probe import scan_probe_session

ROOT = Path(__file__).resolve().parents[1]
SIGNAL = str(UUID(int=2))
SLOW = str(UUID(int=17))


def run(binary, folder, can_writer=None, *, kill_can=False, interrupt_manifest=False, interrupt_events=False, kill_events=False):
    root = folder / "recording"
    if kill_events:
        wrapper = folder / "event-writer"
        victim = quote(str(root / "calibration-events/writer-000004.open.mf4"))
        wrapper.write_text(f'#!/bin/sh\nif [ "$1" = {victim} ]; then kill -KILL $$; fi\n'
                           f'exec {quote(str(binary))} "$@"\n')
        wrapper.chmod(0o700)
        binary = wrapper
    command = [sys.executable, "-m", "engineering.cli", "--editable",
               "--native-writer", binary, "--journal", folder / "journal"]
    if kill_can:
        pid_file = folder / "can.pid"
        wrapper = folder / "can-writer"
        wrapper.write_text(f'#!/bin/sh\necho $$ > {quote(str(pid_file))}\nexec {quote(str(can_writer))} "$@"\n')
        wrapper.chmod(0o700)
        can_writer = wrapper
    if can_writer:
        command.extend(["--native-can-writer", can_writer])
    with subprocess.Popen(command,
                          cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as host:
        def call(command, **fields):
            host.stdin.write(json.dumps(dict(command=command, **fields)) + "\n")
            host.stdin.flush()
            return json.loads(host.stdout.readline())["result"]

        call("record-start", path=str(root), backend="native", profile="A", objects=[SIGNAL],
             diagnostics=[3, 4], diagnostic_segment_rows=1, raw_can=bool(can_writer),
             can_segment_rows=int(bool(can_writer)), online_events=True)
        call("record-add-group", group=1, objects=[SIGNAL, SLOW], periodic=True,
             interval_ns=10_000_000, phase_ns=2)
        call("record-add-group", group=2, objects=[SLOW, SIGNAL], periodic=True,
             interval_ns=40_000_000, phase_ns=1)
        call("frame")
        call("advance-clock", delta_ns=0)
        for _ in range(3):
            call("advance-clock", delta_ns=10_000_000)
        initial = hashlib.sha256((ROOT / "build/host/generated_virtual_bindings.dataset.json").read_bytes()).hexdigest()
        tx = str(UUID(int=4205))
        call("cell", tx=tx, base=initial, object=str(UUID(int=5)), coordinates=[1, 1], value=8.)
        call("prepare", tx=tx)
        call("activate", tx=tx)
        for name, count in (("calibration-events", 5), ("logging-events", 1)):
            nested = root / name
            segments = scan_probe_session(nested)["complete"]
            rows = 0
            for segment in segments:
                with MDF(nested / segment) as event_file:
                    rows += len(event_file.get("System.Event.RecordV1", raw=True).samples)
            assert rows == count
        if can_writer:
            call("can-frame", bus=3, id=291, dlc=15, flags=12, payload=bytes(range(64)).hex())
        end = monotonic() + 2
        while not (root / "D4.open.mf4.0").exists() and not (root / "D4" / "manifest.json").exists():
            assert monotonic() < end, "D4 writer did not finalize its first record"
            sleep(.01)
        call("advance-clock", delta_ns=9_999_996 - int(bool(can_writer)))
        assert (root / "D4" / "manifest.json").is_file()
        assert Mdf(str(root / "D4/segment_000000.mf4")).get_channel_data("Result").tolist() == [0.]
        if can_writer:
            deadline = monotonic() + 2
            online = root / "raw-can/segment_000001.mf4"
            while not online.is_file():
                assert monotonic() < deadline, "CAN segment did not publish online"
                call("advance-clock", delta_ns=0)
                sleep(.01)
            can = Mdf(str(online))
            assert can.get_channel_data("CAN_DataFrame.ID").tolist() == [291]
            assert bytes(can.get_channel_data("CAN_DataFrame.DataBytes")[0]) == bytes(range(64))
            if kill_can:
                os.kill(int(pid_file.read_text()), signal.SIGKILL)
                while call("record-status")["status"] != "INCOMPLETE":
                    assert monotonic() < deadline, "CAN interruption not reported"
                    sleep(.01)
        if interrupt_manifest:
            (root / "raw-can/manifest.json.tmp").mkdir()
        call("frame")
        call("advance-clock", delta_ns=0)
        assert call("record-stop-group", group=1)["values"] == 5
        # The stop command advances one ns. Group 2 runs without group 1.
        call("advance-clock", delta_ns=39_999_999)
        assert call("measure")["samples"]
        if not (kill_can or interrupt_manifest):
            dataset_plan = json.loads((root / "capture-plan.json").read_bytes())
            altered = next(key for key, ref in dataset_plan["revision_references"].items() if ref == 2)
            restore_tx = str(UUID(int=4206))
            call("cell", tx=restore_tx, base=altered, object=str(UUID(int=5)), coordinates=[1, 1], value=0.)
            call("prepare", tx=restore_tx)
            if interrupt_events:
                (root / "calibration-events/manifest.json.tmp").mkdir()
            call("activate", tx=restore_tx)
            recovery = scan_probe_session(root / "calibration-events")
            assert len(recovery["complete"]) == (4 if interrupt_events or kill_events else 7)
            if interrupt_events:
                assert recovery["orphan"] == ["segment_000004.mf4"]
        status = call("record-stop")
        host.stdin.close()
        assert host.wait(timeout=5) == 0
    if interrupt_events or kill_events:
        assert status["status"] == "INCOMPLETE" and "calibration-events" in status["mandatory_stream_errors"]
        assert status["groups"]["2"]["status"] == "COMPLETE"
        return status
    if interrupt_manifest:
        assert status["status"] == "INCOMPLETE" and status["raw_can"]["error"]
        assert status["groups"]["2"]["status"] == "COMPLETE"
        recovery = scan_probe_session(root / "raw-can")
        assert recovery["complete"] == ["segment_000000.mf4", "segment_000001.mf4"]
        assert recovery["orphan"] == ["segment_000002.mf4"]
        return status
    if kill_can:
        assert status["status"] == "INCOMPLETE" and status["raw_can"]["writer_exit"] == -signal.SIGKILL
        assert status["raw_can"]["terminal_loss"] == status["raw_can"]["lost"] == 1
        assert status["groups"]["2"]["status"] == "COMPLETE"
        assert scan_probe_session(root / "raw-can")["complete"] == [
            "segment_000000.mf4", "segment_000001.mf4"]
        return status
    assert status["status"] == "COMPLETE" and status["groups"]["2"]["values"] == 3, status
    catalog = Catalog.load((ROOT / "build/host/generated_virtual_bindings.catalog.json").read_bytes(), 3)
    revisions, checkpoints = resolve_calibration(root, "segment_000000.mf4", catalog)
    assert [identity for _, identity in checkpoints] == [initial, revisions[2].identity, initial]
    assert len(scan_probe_session(root / "logging-events")["complete"]) == 2
    primary = Mdf(str(root / "segment_000000.mf4"))
    assert primary.get_channel_data("Commit").tolist() == [1, 2]
    # Child groups carry their own immutable start anchor and resolve only the
    # verified parent CAL-D interval covering that group's recording lifetime.
    first_revisions, first_history = resolve_calibration(
        root / "group-1", "segment_000000.mf4", catalog)
    second_revisions, second_history = resolve_calibration(
        root / "group-2", "segment_000000.mf4", catalog)
    assert [identity for _, identity in first_history] == [initial, first_revisions[2].identity]
    assert [identity for _, identity in second_history] == [initial, second_revisions[2].identity, initial]
    parent_plan = root / "segment_000000.plan.json"
    parent_plan_bytes = parent_plan.read_bytes()
    parent_plan.write_bytes(parent_plan_bytes + b" ")
    try:
        try:
            resolve_calibration(root / "group-1", "segment_000000.mf4", catalog)
        except ValueError:
            pass
        else:
            raise AssertionError("child calibration resolution accepted a corrupt parent plan")
    finally:
        parent_plan.write_bytes(parent_plan_bytes)
    first = Mdf(str(root / "group-1" / "segment_000000.mf4"))
    second = Mdf(str(root / "group-2" / "segment_000000.mf4"))
    assert first.get_channel_data("CaptureNs").tolist() == [4 + 10_000_000 * i for i in range(5)]
    assert second.get_channel_data("CaptureNs").tolist() == [4 + 40_000_000 * i for i in range(3)]
    for reader, releases in ((first, [1, 1, 1, 1, 2]), (second, [1, 2, 2])):
        assert reader.get_channel_data("Signal.Value1.Commit").tolist() == releases
        assert reader.get_channel_data("Signal.Value1").tolist() == [5. if r == 1 else 7. for r in releases]
        assert reader.get_channel_data("Signal.SlowSequence").tolist() == [1] * len(releases)
        assert reader.get_channel_data("Signal.SlowSequence.Commit").tolist() == [1] * len(releases)
        assert reader.get_channel_data("Signal.SlowSequence.Context").tolist() == [2] * len(releases)
        assert reader.get_channel_data("Signal.SlowSequence.SourceNs").tolist() == [4] * len(releases)
        assert reader.get_channel_data("Signal.SlowSequence.Local").tolist() == [0] + [1] * (len(releases) - 1)
    assert all(item["records"] == 2 and item["lost"] == 0 for item in status["lookup_diagnostics"].values())
    for name in ("D3", "D4"):
        results = [value for path in sorted((root / name).glob("segment_*.mf4"))
                   for value in Mdf(str(path)).get_channel_data("Result").tolist()]
        assert results == [0., 2.]
    if can_writer:
        assert status["raw_can"]["records"] == 3 and status["raw_can"]["lost"] == 0
        assert status["raw_can"]["segments"] == 3
    return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--can-writer", type=Path)
    faults = parser.add_mutually_exclusive_group()
    faults.add_argument("--kill-can", action="store_true")
    faults.add_argument("--interrupt-manifest", action="store_true")
    faults.add_argument("--interrupt-events", action="store_true")
    faults.add_argument("--kill-events", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        print(json.dumps(run(args.binary.resolve(strict=True), Path(directory), args.can_writer, kill_can=args.kill_can,
                             interrupt_manifest=args.interrupt_manifest, interrupt_events=args.interrupt_events,
                             kill_events=args.kill_events), indent=2))
