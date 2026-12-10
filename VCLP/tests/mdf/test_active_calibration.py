import hashlib
import json
import os
import socket
from pathlib import Path
from struct import iter_unpack, pack, unpack
import subprocess
import tempfile
from time import perf_counter_ns
import unittest
from uuid import UUID

import mdfreader

from ci.continuous_daq import ContinuousDaq
from core.catalog.catalog import Catalog
from engineering.common.session import EngineeringSession
from core.datasets.native_image import encode_native_image
from core.datasets.revision import CheckpointHistory, Dataset, checkpoints_from_events
from services.calibration.journal import CalibrationEvents, FileJournal
from services.calibration.local import LocalCalibration
from services.deployment.staging import ComponentStaging
from services.mdf.committed import Observation
from services.mdf.segment_writer import SegmentWriter, Window, recover_capture
from services.standards.committed_measurement import Access, CommittedMeasurement
from services.standards.xcp_mapping import XcpAddressMap
from services.standards.xcplite_readonly import LoopbackReadOnly
from simulation.virtual_ecu.model import VirtualECU

BUILD = Path(__file__).resolve().parents[2] / "build/host"
GAIN, CURVE, MAP = (str(UUID(int=n)) for n in (3, 4, 5))


class NativeBank:
    def __init__(self, process):
        self.process = process
        self.catalog = Catalog.load((BUILD / "generated_virtual_bindings.catalog.json").read_bytes(), 3)
        artifact = json.loads((BUILD / "generated_virtual_bindings.bindings.json").read_bytes())
        self.bindings = [entry for entry in artifact["bindings"] if "structured" in entry]

    def send(self, command):
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()

    def reply(self):
        return self.process.stdout.readline().strip()

    def revision(self):
        self.send("10")
        kind, digest = self.reply().split()
        if kind != "revision":
            raise RuntimeError("native revision unavailable")
        return digest

    def command(self, command):
        self.send(command)
        response = self.reply()
        if response != "cal 0":
            raise RuntimeError(f"native transaction rejected: {response}")

    def prepare(self, base, target):
        bits = int.from_bytes(pack("<d", target.read(GAIN)), "little")
        chunks = []
        for binding in self.bindings:
            layout = binding["structured"]
            image = encode_native_image(self.catalog, target, binding["object_id"],
                                        max_x=layout["max_x"], max_y=layout["max_y"],
                                        fixed=layout["fixed"])
            chunks.extend([str(len(image) // 8), *(str(word) for word, in iter_unpack("<Q", image))])
        self.command(f"7 {base} {target.identity} {bits} " + " ".join(chunks))

    def activate(self):
        self.command("8")

    def abort(self):
        self.command("9")


@unittest.skipUnless((BUILD / "vclp_virtual_runtime").is_file(), "build the native host fixture first")
class ActiveCalibration(unittest.TestCase):
    def test_native_activation_history_without_signal_publication(self):
        catalog = Catalog.load((BUILD / "generated_virtual_bindings.catalog.json").read_bytes(), 3)
        artifact = (BUILD / "generated_virtual_bindings.dataset.json").read_bytes()
        initial = Dataset.load(catalog, artifact, hashlib.sha256(artifact).hexdigest())
        intermediate = Dataset.create(catalog, {GAIN: 3., CURVE: initial.read(CURVE),
                                                MAP: initial.read(MAP)})
        changed = initial.read(MAP)
        changed["values"][1][1] = 8.
        target = Dataset.create(catalog, {GAIN: 3., CURVE: initial.read(CURVE), MAP: changed})
        ecu = VirtualECU(42)
        ecu.boot()
        boot = ecu.nodes[1].boot_id
        mapping = XcpAddressMap(catalog, 3)
        measurement = CommittedMeasurement(mapping, 3, catalog.sha256,
                                           extension=0x80, boot=bytes.fromhex(boot))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "session"
            writer = SegmentWriter(root, {1: "Derived"}, catalog=catalog,
                                   datasets=(initial, target, intermediate), activation_events=True,
                                   depth=64)
            journal = FileJournal(root / "transactions.jsonl")
            encoder = CalibrationEvents(UUID(hex=boot), UUID(int=4), UUID(int=5),
                                        generation=3, domain=9, node=1, core=0)

            def persist(entry):
                journal(entry)
                self.assertTrue(writer.submit(Window(events=encoder.transition(entry),
                                                     end_ns=entry.time_ns)))

            process = subprocess.Popen([BUILD / "vclp_virtual_runtime", "--calibration-trace"], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, text=True, bufsize=1)
            bank = NativeBank(process)
            live = []

            endpoint = daq = None

            def frame(now, seq):
                bank.send(f"1 0 {seq} 0 {now} {now} 1 {boot} 0204000000000000")
                self.assertEqual(bank.reply(), "rx 0")
                bank.send("2")
                row = Observation.from_native_line(bank.reply().removeprefix("data "))
                self.assertEqual(bank.reply(), "drained")
                bank.send("11")
                tag, binding, ordinal, status, payload = bank.reply().split()
                self.assertEqual(tag, "trace")
                self.assertEqual(bank.reply(), "traces 0")
                lookup = (now, int(binding), int(ordinal), int(status), row.release,
                          bytes.fromhex(payload))
                self.assertTrue(writer.submit(Window((row,), end_ns=now, lookups=(lookup,))))
                measurement.publish((row,))
                raw = measurement.read(Access(0x80, 2, 8), 3, catalog.sha256)
                live.append(unpack("<d", raw)[0])
                if endpoint:
                    endpoint.emit_commit()

            try:
                if library := os.environ.get("VCLP_CALIBRATION_DAQ"):
                    endpoint = LoopbackReadOnly(library, mapping, measurement)
                    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reserve:
                        reserve.bind(("127.0.0.1", 0))
                        port = reserve.getsockname()[1]
                    endpoint.start(port)
                    daq = ContinuousDaq(port, endpoint.event)
                bank.send(boot)
                service = LocalCalibration(catalog, initial, bank, authorize=lambda actor, *_:
                                           actor == "engineer", journal=persist)
                self.assertTrue(writer.submit(Window(events=(encoder.checkpoint(0, initial.identity),))))
                staging = ComponentStaging(Path(directory) / "staging", {target.identity: len(target.serialized)})
                part = target.serialized[:16]
                staging.upload_chunk(target.identity, 0, part)
                engineer = EngineeringSession("engineer", calibration=service, measurement=measurement,
                                              authorize=lambda *_: True,
                                              recording_status=lambda: recover_capture(root),
                                              deployment_status=lambda: staging.status(target.identity))
                other = EngineeringSession("viewer", calibration=service, authorize=lambda *_: True)
                self.assertEqual(engineer.status()["active_revision"], initial.identity)
                self.assertEqual(engineer.deployment()["received"], len(part))
                self.assertEqual([obj["object_id"] for obj in engineer.catalog(parameters_only=True)["objects"]],
                                 [GAIN, CURVE, MAP])
                self.assertTrue(engineer.compare(intermediate))
                frame(1, 1)
                _, observed = engineer.sample((Access(0x80, 2, 8),), 3, catalog.sha256)
                self.assertEqual(unpack("<d", observed[0])[0], 5.)
                with self.assertRaises(PermissionError):
                    service.stage(UUID(int=1), "viewer", initial.identity, target, 2)
                first = engineer.stage(UUID(int=2), initial.identity, intermediate, 3)
                with self.assertRaises(PermissionError):
                    other.prepare(first, 4)
                same_principal = EngineeringSession("engineer", calibration=service, authorize=lambda *_: True)
                with self.assertRaises(PermissionError):
                    same_principal.stage(first, initial.identity, intermediate, 4)
                engineer.validate(first, 4)
                second = service.stage(UUID(int=3), "engineer", intermediate.identity, target, 4)
                engineer.prepare(first, 5)
                with self.assertRaisesRegex(RuntimeError, "reserved"):
                    service.prepare(second, 6)
                engineer.activate_at_boundary(first, 7)
                self.assertEqual(engineer.outcome(first), "APPLIED")
                self.assertEqual(engineer.history(), (initial.identity, intermediate.identity))
                started = perf_counter_ns()
                cell = engineer.stage_cell(UUID(int=7), intermediate.identity, MAP, (1, 1), 8., 8,
                                           operation="add")
                engineer.prepare(cell, 8)
                engineer.activate_at_boundary(cell, 9)
                activation_ms = (perf_counter_ns() - started) / 1e6
                if os.environ.get("VCLP_CALIBRATION_TIMING"):
                    print(f"cell command to confirmed host activation: {activation_ms:.3f} ms")
                self.assertEqual(bank.revision(), target.identity)
                self.assertEqual(engineer.stage_cell(cell, intermediate.identity, MAP, (1, 1), 8., 9, operation="add"), cell)
                self.assertEqual(engineer.outcome(cell), "APPLIED")
                with self.assertRaisesRegex(ValueError, "stale"):
                    engineer.stage_cell(UUID(int=8), initial.identity, MAP, (1, 1), 9., 9)
                frame(10, 2)
                with self.assertRaisesRegex(ValueError, "stale"):
                    tx = service.stage(UUID(int=4), "engineer", initial.identity, intermediate, 11)
                    service.prepare(tx, 12)
                aborted = service.stage(UUID(int=5), "engineer", target.identity, intermediate, 13)
                service.prepare(aborted, 14)
                service.abort(aborted, 15)
                decrement = engineer.stage_cell(UUID(int=9), target.identity, MAP, (1, 1), -8., 16,
                                                operation="add")
                engineer.prepare(decrement, 16)
                engineer.activate_at_boundary(decrement, 17)
                self.assertEqual(bank.revision(), intermediate.identity)
                rollback = service.stage_rollback(UUID(int=6), "engineer", initial.identity, 17)
                service.prepare(rollback, 17)
                service.activate_at_boundary(rollback, 18)
                bank.send("3")
                self.assertEqual(bank.reply(), "terminal 0")
                process.stdin.close()
                self.assertEqual(process.wait(timeout=5), 0)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                process.stdin.close()
                process.stdout.close()
                result = writer.close()
                if endpoint:
                    try:
                        if daq:
                            daq.close()
                    finally:
                        endpoint.close()
            self.assertEqual(result["status"], "COMPLETE")
            self.assertEqual(engineer.recording()["status"], "COMPLETE")
            events, recorded, lookups = [], [], []
            for segment in sorted(root.glob("segment_*.mf4")):
                reader = mdfreader.Mdf(str(segment))
                if "System.Event.RecordV1" in reader:
                    events.extend(bytes(row) for row in reader.get_channel_data("System.Event.RecordV1"))
                if "Derived" in reader:
                    recorded.extend(reader.get_channel_data("Derived"))
                    anchors = checkpoints_from_events(bytes(data) for data in reader.get_channel_data(
                        "Calibration.SegmentAnchor.RecordV1"))
                    isolated = {digest: (root / f"dataset-{digest}.json").read_bytes()
                                for _, digest in anchors}
                    segment_history = CheckpointHistory(catalog, anchors, isolated)
                    self.assertEqual(segment_history.at(10).identity,
                                     initial.identity if len(recorded) == 1 else target.identity)
                    lookups.extend(bytes(data) for data in reader.get_channel_data(
                        "Calibration.Lookup.RecordV1"))
            entries = checkpoints_from_events(events)
            self.assertEqual(entries, ((0, initial.identity), (7, intermediate.identity),
                                       (9, target.identity), (17, intermediate.identity), (18, initial.identity)))
            objects = {rev.identity: (root / f"dataset-{rev.identity}.json").read_bytes()
                       for rev in (initial, intermediate, target)}
            history = CheckpointHistory(catalog, entries, objects)
            self.assertEqual([history.at(time).read(GAIN) for time in (1, 8, 10, 19)],
                             [2., 3., 3., 2.])
            # DBC input is 2. Curve contributes 1; the upper-right map cell has weight 1/4.
            self.assertEqual(recorded, [5., 9.])
            for payload, revision, result in zip(lookups, (initial, target), (0., 2.), strict=True):
                digest, x, y, tx, ty, output, *indices = unpack("<32s5d6I", payload)
                self.assertEqual(digest.hex(), revision.identity)
                self.assertEqual((x, y, tx, ty, output), (2., 1., .5, .5, result))
                self.assertEqual(indices, [0, 1, 0, 1, 0, 1])
            self.assertEqual(live, recorded)
            if daq:
                self.assertEqual([unpack("<d", value)[0] for value in daq.values], recorded)
            audit = [json.loads(line) for line in (root / "transactions.jsonl").read_text().splitlines()]
            self.assertTrue(any(row["actor"] == "viewer" and row["outcome"] == "REJECTED"
                                for row in audit))
            self.assertTrue(any(row["phase"] == "ABORT" for row in audit))

    def test_group_replay_and_corrupted_artifact_fail_closed(self):
        catalog = Catalog.load((BUILD / "generated_virtual_bindings.catalog.json").read_bytes(), 3)
        dataset = Dataset.create(catalog, {GAIN: 2.})
        groups = UUID(int=4), UUID(int=5)
        encoders = [CalibrationEvents(UUID(int=1), group, UUID(int=6),
                                      generation=3, domain=9, node=1, core=0)
                    for group in groups]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "session"
            writer = SegmentWriter(root, {}, catalog=catalog, datasets=(dataset,),
                                   activation_events=True)
            try:
                self.assertTrue(writer.submit(Window(events=tuple(
                    encoder.checkpoint(index, dataset.identity)
                    for index, encoder in enumerate(encoders)))))
            finally:
                self.assertEqual(writer.close()["status"], "COMPLETE")
            recording = mdfreader.Mdf(str(root / "segment_000000.mf4"))
            payloads = [bytes(row) for row in recording.get_channel_data("System.Event.RecordV1")]
            for index, group in enumerate(groups):
                self.assertEqual(checkpoints_from_events(payloads, group=group),
                                 ((index, dataset.identity),))

            broken = Path(directory) / "broken"
            writer = SegmentWriter(broken, {}, catalog=catalog, datasets=(dataset,),
                                   activation_events=True)
            (broken / f"dataset-{dataset.identity}.json").write_bytes(b"corrupted")
            try:
                self.assertTrue(writer.submit(Window(events=(encoders[0].checkpoint(9, dataset.identity),))))
            finally:
                report = writer.close()
            self.assertEqual(report["status"], "INCOMPLETE")
            self.assertEqual(report["segments"], 0)
            self.assertIn("corrupted dataset artifact", report["error"])
