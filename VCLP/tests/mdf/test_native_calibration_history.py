"""Focused tests for admitted revision capacity and immutable child history."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import UUID

from services.calibration.journal import CalibrationEvents
from services.mdf.native_calibration import resolve_calibration
from services.mdf.native_segments import NativeSegments
from services.mdf.session_probe import publish_manifest
from services.mdf.native_session import NativeSession
from core.datasets.revision import checkpoints_from_events


class NativeCalibrationHistory(unittest.TestCase):
    def test_child_start_anchor_uses_native_session_checkpoint_path(self):
        revision = hashlib.sha256(b"active dataset").hexdigest()
        session = object.__new__(NativeSession)
        session.encoder = CalibrationEvents(UUID(int=1), UUID(int=2), UUID(int=3),
                                            generation=1, domain=1, node=1, core=0)
        row = session._checkpoint_event(42, revision)
        self.assertEqual(row["time_ns"], 42)
        self.assertEqual(checkpoints_from_events((bytes.fromhex(row["record_v1"]),)),
                         ((42, revision),))

    def test_revision_admission_is_preflight_only(self):
        raw = b"canonical dataset bytes"
        identity = hashlib.sha256(raw).hexdigest()
        candidate = SimpleNamespace(identity=identity, serialized=raw, catalog_hash="catalog")
        session = object.__new__(NativeSession)
        session.references = {hashlib.sha256(bytes([value])).hexdigest(): value + 1
                              for value in range(31)}
        session.context = {"catalog": "catalog"}
        session.session_global = False
        session.event_exhausted = False
        session.event_errors = {}
        session.online_events = False
        session.events = []
        session.event_capacity = 1

        # A child does not reserve the parent's CAL-D stream, but its own
        # immutable 32-entry dictionary is enforced without mutation.
        session.reserve_activation(candidate)
        self.assertEqual(len(session.references), 31)
        candidate2 = SimpleNamespace(identity=hashlib.sha256(b"second").hexdigest(),
                                     serialized=b"second", catalog_hash="catalog")
        session.reserve_activation(candidate2)
        session.references[candidate2.identity] = 32
        candidate3 = SimpleNamespace(identity=hashlib.sha256(b"third").hexdigest(),
                                     serialized=b"third", catalog_hash="catalog")
        before = dict(session.references)
        with self.assertRaisesRegex(ValueError, "capacity exhausted"):
            session.reserve_activation(candidate3)
        self.assertEqual(session.references, before)
        invalid = SimpleNamespace(identity=identity, serialized=raw, catalog_hash="other-catalog")
        with self.assertRaisesRegex(ValueError, "Catalog admission"):
            session.reserve_activation(invalid)

        parent = object.__new__(NativeSession)
        parent.references = {}
        parent.context = {"catalog": "catalog"}
        parent.session_global = True
        parent.event_exhausted = False
        parent.event_errors = {}
        parent.online_events = False
        parent.events = []
        parent.event_capacity = 3
        with self.assertRaisesRegex(ValueError, "mandatory calibration event reservation"):
            parent.reserve_activation(candidate)
        self.assertEqual(parent.references, {})

    def test_child_history_uses_final_manifest_bound_parent_plan(self):
        catalog_hash = "a" * 64
        parent_id = "parent-session"
        initial = hashlib.sha256(b"dataset-a").hexdigest()
        changed = hashlib.sha256(b"dataset-b").hexdigest()
        artifacts = {initial: b"dataset-a", changed: b"dataset-b"}
        encoder = CalibrationEvents(UUID(int=1), UUID(int=2), UUID(int=3),
                                    generation=1, domain=1, node=1, core=0)
        def checkpoint(time_ns, revision):
            return encoder.checkpoint(time_ns, revision)[1].encode().hex()
        parent_events = [
            {"time_ns": 1, "record_v1": checkpoint(1, initial)},
            {"time_ns": 5, "record_v1": checkpoint(5, changed)},
            {"time_ns": 9, "record_v1": checkpoint(9, initial)},
        ]
        child_anchor = [{"time_ns": 3, "record_v1": checkpoint(3, initial)}]
        revisions = {initial: 1, changed: 2}
        parent_plan = {"source": {"catalog": catalog_hash}, "contexts": [],
                       "revision_references": revisions, "calibration_events": parent_events,
                       "calibration_event_count": len(parent_events), "online_events": {},
                       "recording_session_id": parent_id}
        child_plan = {"source": {"catalog": catalog_hash}, "contexts": [],
                      "revision_references": revisions, "calibration_events": child_anchor,
                      "calibration_event_count": 0, "online_events": {},
                      "recording_session_id": "child-session",
                      "parent_recording_session_id": parent_id,
                      "parent_calibration_history": {"recording_session_id": parent_id,
                          "event_start_index": 1,
                          "event_end_index": 2}}
        catalog = SimpleNamespace(sha256=catalog_hash)
        def load_dataset(_catalog, payload, expected):
            if hashlib.sha256(payload).hexdigest() != expected:
                raise ValueError("dataset checksum mismatch")
            return SimpleNamespace(identity=expected)

        with TemporaryDirectory() as directory:
            for layout in ("segmented", "unsegmented"):
                root = Path(directory) / layout / "parent"
                group = root / "group-1"
                group.mkdir(parents=True)
                for identity in revisions:
                    (root / f"dataset-{identity}.json").write_bytes(artifacts[identity])
                    (group / f"dataset-{identity}.json").write_bytes(artifacts[identity])
                final_raw = json.dumps(parent_plan, sort_keys=True).encode()
                (root / "capture-plan.json").write_bytes(final_raw)
                parent_segments = NativeSegments(root)
                if layout == "segmented":
                    early = dict(parent_plan, calibration_events=parent_events[:1],
                                 calibration_event_count=1)
                    (root / "early.json").write_bytes(json.dumps(early, sort_keys=True).encode())
                    first = root / "first.mf4"
                    first.write_bytes(b"parent segment before later activation")
                    parent_segments.publish(0, first,
                                            segment_plan=json.dumps(early, sort_keys=True).encode())
                    later = root / "later.mf4"
                    later.write_bytes(b"parent segment after later activation")
                    parent_segments.publish(1, later,
                                            segment_plan=json.dumps(parent_plan, sort_keys=True).encode())
                    parent_manifest = json.loads((root / "manifest.json").read_bytes())
                    parent_manifest["plan_sha256"] = hashlib.sha256(final_raw).hexdigest()
                    publish_manifest(root, parent_manifest)
                else:
                    only = root / "only.mf4"
                    only.write_bytes(b"unsegmented parent recording")
                    parent_segments.publish(0, only, plan_sha256=hashlib.sha256(final_raw).hexdigest(),
                                            segment_plan=final_raw)

                (group / "capture-plan.json").write_text(json.dumps(child_plan))
                child_segment = group / "pending.mf4"
                child_segment.write_bytes(b"child segment")
                NativeSegments(group).publish(0, child_segment,
                                              segment_plan=json.dumps(child_plan, sort_keys=True).encode())
                with patch("services.mdf.native_calibration.Dataset.load", side_effect=load_dataset):
                    _, checkpoints = resolve_calibration(group, "segment_000000.mf4", catalog)
                    self.assertEqual(checkpoints, ((3, initial), (5, changed)))
                    plan_path = root / "capture-plan.json"
                    original = plan_path.read_bytes()
                    plan_path.write_bytes(original + b" ")
                    with self.assertRaises(ValueError):
                        resolve_calibration(group, "segment_000000.mf4", catalog)
                    plan_path.write_bytes(original)
                    (group / f"dataset-{changed}.json").write_bytes(b"corrupt")
                    with self.assertRaisesRegex(ValueError, "dataset checksum"):
                        resolve_calibration(group, "segment_000000.mf4", catalog)


if __name__ == "__main__":
    unittest.main()
