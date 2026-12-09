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
