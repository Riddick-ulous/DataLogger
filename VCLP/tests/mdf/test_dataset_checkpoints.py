from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

import mdfreader

from core.catalog.catalog import Catalog
from core.datasets.revision import CheckpointHistory, Dataset, checkpoints_from_events
from core.diagnostics.events import CoreEvent
from services.mdf.committed import write_committed


class DatasetCheckpoints(unittest.TestCase):
    def test_reconstruct_snapshot_from_independent_mdf_event_readback(self):
        parameter = str(UUID(int=4))
        model = Catalog([{"object_id": parameter, "kind": "parameter", "name": "Gain",
                          "type": {"kind": "u32"}, "unit": "1", "dimension": "scalar",
                          "owner": "Task", "source_key": "test:gain",
                          "capabilities": ["calibratable"]}], {"1": "scalar"}, 1)
        revisions = [Dataset.create(model, {parameter: value}) for value in (7, 9)]
        pairs = [(time, CoreEvent(1, 16, 5, 1, 0, time, seq, UUID(int=1), 0, 0, 255,
                                  1, time, UUID(int=2), bytes.fromhex(revision.identity),
                                  1, seq, UUID(int=3)))
                 for seq, (time, revision) in enumerate(zip((10, 20), revisions))]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "datasets.mf4"
            write_committed(path, (), {}, core_events=pairs)
            records = mdfreader.Mdf(str(path)).get_channel_data("System.Event.RecordV1")
            checkpoints = checkpoints_from_events(bytes(data) for data in records)
        history = CheckpointHistory(model, checkpoints,
                                    {rev.identity: rev.serialized for rev in revisions})
        self.assertEqual(history.at(19).read(parameter), 7)
        self.assertEqual(history.at(20).read(parameter), 9)
        with self.assertRaises(ValueError):
            CheckpointHistory(model, checkpoints, {})

    def test_native_publication_references_reconstructable_fixture_dataset(self):
        from services.mdf.committed import Observation
        from simulation.virtual_ecu.runtime_replay import run_capture

        build = Path(__file__).resolve().parents[2] / "build/host"
        if not (build / "vclp_virtual_runtime").is_file():
            self.skipTest("build the native host fixture first")
        model = Catalog.load((build / "generated_virtual_bindings.catalog.json").read_bytes(), 3)
        rows = [Observation.from_native_line(line)
                for line in run_capture(build / "vclp_virtual_runtime")[0].rows]
        self.assertTrue(rows)
        first = rows[0]
        self.assertEqual(len(first.parameter_revision), 32)
        artifact = (build / "generated_virtual_bindings.dataset.json").read_bytes()
        revision = Dataset.load(model, artifact, first.parameter_revision.hex())
        from services.mdf.segment_writer import SegmentWriter, Window

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "session"
            writer = SegmentWriter(root, {first.slot: "Derived"}, catalog=model,
                                   datasets=(revision,), dataset_group=UUID(int=4))
            try:
                self.assertTrue(writer.submit(Window(tuple(rows[:1]))))
                self.assertTrue(writer.submit(Window(tuple(rows[1:]))))
            finally:
                report = writer.close()
            self.assertEqual(report["status"], "COMPLETE")
            self.assertEqual(list(root.glob("dataset-*.json")),
                             [root / f"dataset-{revision.identity}.json"])
            artifact = (root / f"dataset-{revision.identity}.json").read_bytes()
            recording = mdfreader.Mdf(str(root / "segment_000000.mf4"))
            later = mdfreader.Mdf(str(root / "segment_000001.mf4"))
            self.assertNotIn("System.Event.RecordV1", later)
            self.assertTrue(all(recording.get_channel_data("Derived.ParameterRevisionPresent")))
            words = [recording.get_channel_data(f"Derived.ParameterRevision{offset}")
                     for offset in range(0, 32, 8)]
            for row, parts in zip(rows[:1], zip(*words), strict=True):
                digest = b"".join(int(part).to_bytes(8, "big") for part in parts)
                self.assertEqual(digest, row.parameter_revision)
            records = recording.get_channel_data("System.Event.RecordV1")
            entries = checkpoints_from_events(bytes(data) for data in records)
        history = CheckpointHistory(model, entries, {revision.identity: artifact})
        self.assertEqual(history.at(first.dispatch_ns).identity, revision.identity)

    def test_writer_records_revision_transitions_and_rejects_missing_artifact(self):
        from services.mdf.committed import Observation
        from services.mdf.segment_writer import SegmentWriter, Window, recover_capture

        parameter = str(UUID(int=4))
        model = Catalog([{"object_id": parameter, "kind": "parameter", "name": "Gain",
                          "type": {"kind": "u32"}, "unit": "1", "dimension": "scalar",
                          "owner": "Task", "source_key": "test:gain",
                          "capabilities": ["calibratable"]}], {"1": "scalar"}, 1)
        revisions = [Dataset.create(model, {parameter: value}) for value in (7, 9)]
        first = Observation(UUID(int=1).bytes, 1, 0, 1, 1, 1, 1, 10, 1, 0,
                            1, 100, 10, 1, 0, 1, 5, bytes.fromhex(revisions[0].identity))
        changed = replace(first, commit=2, release=2, dispatch_ns=20,
                          parameter_revision=bytes.fromhex(revisions[1].identity))
        missing = replace(changed, commit=3, release=3, dispatch_ns=30,
                          parameter_revision=b"x" * 32)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "session"
            writer = SegmentWriter(root, {1: "Derived"}, catalog=model, datasets=revisions,
                                   dataset_group=UUID(int=4))
            try:
                self.assertTrue(writer.submit(Window((first, changed))))
                self.assertTrue(writer.submit(Window((missing,))))
            finally:
                report = writer.close()
            self.assertEqual(report["status"], "INCOMPLETE")
            self.assertEqual(report["failed_observations"], 1)
            self.assertIn("unregistered", report["error"])
            scan = recover_capture(root)
            self.assertEqual(scan["segments"], ("segment_000000.mf4",))
            found = mdfreader.Mdf(str(root / scan["segments"][0]))
            entries = checkpoints_from_events(
                bytes(data) for data in found.get_channel_data("System.Event.RecordV1"))
            artifacts = {p.stem.removeprefix("dataset-"): p.read_bytes()
                         for p in root.glob("dataset-*.json")}
            history = CheckpointHistory(model, entries, artifacts)
            self.assertEqual(history.at(19).read(parameter), 7)
            self.assertEqual(history.at(20).read(parameter), 9)
