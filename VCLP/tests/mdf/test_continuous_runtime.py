from pathlib import Path
from queue import Empty
from struct import unpack
import tempfile
from threading import Event
import unittest

import mdfreader

from core.catalog.catalog import Catalog
from services.capture.fanout import ObservationFanout
from services.mdf.segment_writer import SegmentWriter, Window, recover_capture
from services.mdf.session_probe import scan_probe_session
from services.standards.committed_measurement import Access, CommittedMeasurement
from services.standards.xcp_mapping import XcpAddressMap
from simulation.virtual_ecu.continuous import run

BUILD = Path(__file__).resolve().parents[2] / "build/host"
FIXTURE = BUILD / "vclp_virtual_runtime"
CATALOG = BUILD / "generated_virtual_bindings.catalog.json"


@unittest.skipUnless(FIXTURE.is_file() and CATALOG.is_file(), "build the pinned host runtime")
class ContinuousRuntime(unittest.TestCase):
    def test_multi_segment_can_mdf_and_independent_measurement_consumer(self):
        catalog = Catalog.load(CATALOG.read_bytes(), 3)
        mapping = XcpAddressMap(catalog, 3)
        fanout = ObservationFanout({"fast": 2, "stalled": 1})
        values = []
        live_commits = []
        session = None
        active_boot = None

        def observe(boot, rows):
            nonlocal session, active_boot
            fanout.publish(boot, rows)
            _, batch = fanout.take("fast")
            if boot != active_boot:
                if session is not None:
                    session.invalidate()
                    with self.assertRaises(LookupError):
                        session.read(Access(0x80, 2, 8), 3, catalog.sha256)
                session = CommittedMeasurement(mapping, 3, catalog.sha256,
                                               extension=0x80, boot=bytes.fromhex(boot))
                active_boot = boot
            session.publish(batch)
            identity, data = session.sample((Access(0x80, 2, 8),), 3, catalog.sha256)
            self.assertEqual(identity[0].hex(), boot)
            self.assertEqual(identity[-1], rows[0].commit)
            live_commits.append((identity[0], identity[-1]))
            values.append(unpack("<d", data[0])[0])

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "session"
            writer = SegmentWriter(root, {1: "Derived"}, depth=32)
            try:
                latency = run(FIXTURE, writer, frames=120, frames_per_segment=15,
                              reboot_at=(57, 91), observation=observe)
            finally:
                report = writer.close()
            self.assertEqual(report["status"], "COMPLETE")
            self.assertEqual(recover_capture(root)["status"], "COMPLETE")
            self.assertEqual(len(latency), 120)
            self.assertEqual(fanout.drops, {"fast": 0, "stalled": 119})
            self.assertEqual(fanout.take("stalled")[1][0].commit, 1)
            with self.assertRaises(Empty):
                fanout.take("stalled")
            scan = scan_probe_session(root)
            self.assertGreater(len(scan["complete"]), 3)
            persisted = []
            recorded_commits = []
            committed_bytes = []
            raw_count = 0
            core_ticks = 0
            for name in sorted(scan["complete"]):
                reader = mdfreader.Mdf(str(root / name))
                persisted.extend(reader.get_channel_data("Derived").tolist())
                recorded_commits.extend(
                    (int(hi).to_bytes(8, "big") + int(lo).to_bytes(8, "big"), int(seq))
                    for hi, lo, seq in zip(reader.get_channel_data("Derived.Boot0"),
                                           reader.get_channel_data("Derived.Boot8"),
                                           reader.get_channel_data("Derived.Commit"), strict=True))
                raw_count += len(reader.get_channel_data("CAN_DataFrame.ID"))
                if "System.Can.0.Rx" in reader:
                    core_ticks += 1
                    self.assertEqual(reader.get_channel_data("System.Logging.State").tolist(), [2])
                    self.assertEqual(reader.get_channel_data("System.Logging.Committed.Quality").tolist(), [1])
                    committed_bytes.extend(reader.get_channel_data("System.Logging.Committed").tolist())
            self.assertEqual(raw_count, 120)
            self.assertEqual(core_ticks, 2)
            expected = [131 + index / 2 if not index % 2 else 65
                        for index in range(120)]
            self.assertEqual(values, expected)
            self.assertEqual(persisted, values)
            self.assertEqual(recorded_commits, live_commits)
            self.assertEqual(committed_bytes[0], 0)
            self.assertEqual(committed_bytes, sorted(committed_bytes))
            for access in (Access(0, 2, 8), Access(0x80, 1, 8),
                           Access(0x80, 2, 7), Access(0x80, 0xffffffff, 8)):
                with self.assertRaises((PermissionError, ValueError)):
                    session.read(access, 3, catalog.sha256)
            with self.assertRaises(ValueError):
                session.read(Access(0x80, 2, 8), 4, catalog.sha256)

    def test_writer_stall_accounts_for_terminal_overflow(self):
        entered, release = Event(), Event()

        def hook(stage):
            if stage == "after_open_sync":
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("test did not release stalled writer")

        with tempfile.TemporaryDirectory() as directory:
            writer = SegmentWriter(Path(directory) / "session", {}, depth=1, stage_hook=hook)
            try:
                entry = Window(end_ns=100, terminal_loss=1)
                self.assertTrue(writer.submit(entry))
                self.assertTrue(entered.wait(5))
                self.assertTrue(writer.submit(entry))
                self.assertFalse(writer.submit(entry))
            finally:
                release.set()
                report = writer.close()
            self.assertEqual(report["dropped_windows"], 1)
            self.assertEqual(report["terminal_capture_loss"], 3)
            self.assertEqual(report["status"], "INCOMPLETE")
            self.assertEqual(len(scan_probe_session(writer.root)["complete"]), 2)

    def test_interrupted_rotation_leaves_orphan_and_marks_session_incomplete(self):
        def hook(stage):
            if stage == "after_segment_rename":
                raise OSError("interrupted finalization")

        with tempfile.TemporaryDirectory() as directory:
            writer = SegmentWriter(Path(directory) / "session", {}, stage_hook=hook)
            self.assertTrue(writer.submit(Window(end_ns=100, terminal_loss=1)))
            report = writer.close()
            self.assertEqual(report["status"], "INCOMPLETE")
            self.assertEqual(report["segments"], 0)
            self.assertIn("interrupted finalization", report["error"])
            self.assertEqual(report["failed_windows"], 1)
            scan = scan_probe_session(writer.root)
            self.assertEqual(scan["complete"], [])
            self.assertEqual(scan["orphan"], ["segment_000000.mf4"])
            self.assertEqual(recover_capture(writer.root)["status"], "INCOMPLETE")

    def test_interrupted_input_does_not_finalize_as_complete(self):
        import json

        with tempfile.TemporaryDirectory() as directory:
            writer = SegmentWriter(Path(directory) / "session", {})
            path = writer.root / "capture_status.json"
            self.assertEqual(json.loads(path.read_text())["status"], "OPEN")
            self.assertEqual(recover_capture(writer.root)["status"], "INCOMPLETE")
            writer.fail_input(EOFError("native process disconnected"))
            report = writer.close()
            self.assertEqual(report["status"], "INCOMPLETE")
            self.assertEqual(report["input_error"], "native process disconnected")
            self.assertEqual(json.loads(path.read_text()), report)

    def test_disconnect_invalidates_measurement_until_new_boot(self):
        catalog = Catalog.load(CATALOG.read_bytes(), 3)
        mapping = XcpAddressMap(catalog, 3)
        session = None
        boots, invalidations, recorded_times = [], [], []
        last_rows = ()
        access = Access(0x80, 2, 8)

        def observe(boot, rows):
            nonlocal session, last_rows
            if session is None:
                boots.append(boot)
                session = CommittedMeasurement(mapping, 3, catalog.sha256,
                                               extension=0x80, boot=bytes.fromhex(boot))
                self.assertEqual(rows[0].commit, 1)
            session.publish(rows)
            last_rows = rows
            session.read(access, 3, catalog.sha256)

        def invalidate(boot, now):
            nonlocal session
            invalidations.append((boot, now))
            session.retire()
            with self.assertRaises(PermissionError):
                session.publish(last_rows)
            with self.assertRaises(LookupError):
                session.read(access, 3, catalog.sha256)
            session = None

        with tempfile.TemporaryDirectory() as directory:
            writer = SegmentWriter(Path(directory) / "session", {1: "Derived"}, depth=16)
            try:
                run(FIXTURE, writer, frames=12, frames_per_segment=3, disconnect_at=(3, 8),
                    reboot_at=(5, 10), observation=observe, invalidate=invalidate)
            finally:
                report = writer.close()
            self.assertEqual(report["status"], "COMPLETE")
            self.assertEqual(len(set(boots)), 3)
            self.assertEqual([ns for _, ns in invalidations], [30_000_000, 80_000_000, 120_000_000])
            for name in sorted(scan_probe_session(writer.root)["complete"]):
                df = mdfreader.Mdf(str(writer.root / name))
                recorded_times.extend(df.get_channel_data("Derived.SourceNs").tolist())
            self.assertEqual(recorded_times, [i * 10_000_000 for i in (0, 1, 2, 5, 6, 7, 10, 11)])

    def test_core_continues_during_disconnect_with_invalid_can(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = SegmentWriter(Path(directory) / "session", {1: "Derived"}, depth=32)
            try:
                run(FIXTURE, writer, frames=105, frames_per_segment=30,
                    disconnect_at=(95,), reboot_at=(103,))
            finally:
                report = writer.close()
            self.assertEqual(report["status"], "COMPLETE")
            core_samples = []
            for name in sorted(scan_probe_session(writer.root)["complete"]):
                df = mdfreader.Mdf(str(writer.root / name))
                if "System.Can.0.Rx" in df:
                    core_samples.append((df.get_channel_data("System.Can.0.Rx.Quality").tolist(),
                                         df.get_channel_data("System.Logging.Dropped").tolist(),
                                         df.get_channel_data("System.Logging.Dropped.Quality").tolist()))
            self.assertEqual(core_samples, [([1], [0], [1]), ([0], [0], [1])])

    def test_recovery_does_not_authorize_segments_from_corrupt_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = SegmentWriter(Path(directory) / "session", {})
            writer.submit(Window(end_ns=100, terminal_loss=1))
            writer.close()
            (writer.root / "manifest.json").write_text("{")
            recovered = recover_capture(writer.root)
            self.assertEqual(recovered["status"], "INCOMPLETE")
            self.assertEqual(recovered["segments"], ())
            self.assertIn("manifest_error", recovered)
