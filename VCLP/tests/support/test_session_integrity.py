from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID
from ci.inspect_session import inspect


class SessionIntegrity(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.manifest = {'schema_version': 1, 'session_id': str(UUID(int=1)), 'segments': []}
        self.segment(0)
        self.write_manifest()
        self.write_status('COMPLETE', 1)

    def segment(self, index):
        name = f'segment_{index:06d}.mf4'
        # Opaque bytes exercise commit metadata only; not a valid MDF fixture.
        data = f'opaque test bytes {index}'.encode()
        (self.root / name).write_bytes(data)
        self.manifest['segments'].append(dict(name=name, sha256=sha256(data).hexdigest(), status='COMPLETE'))

    def write_manifest(self):
        (self.root / 'manifest.json').write_text(json.dumps(self.manifest))

    def write_status(self, status, count):
        (self.root / 'capture_status.json').write_text(json.dumps({'status': status, 'segments': count}))

    def test_metadata_only(self):
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        result = inspect(self.root)
        self.assertEqual(result['metadata_status'], 'COMPLETE')
        self.assertEqual(result['scan']['complete'], ['segment_000000.mf4'])
        self.assertEqual(result['qualification'], 'NOT_EVALUATED')
        expected = 'NOT_RUN' if importlib.util.find_spec('mdfreader') else 'BLOCKED_MISSING_MDFREADER'
        self.assertEqual(result['mdf_readback']['status'], expected)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_missing_corrupt_orphan_open_and_gaps(self):
        self.segment(2)
        self.segment(4)
        self.write_manifest()
        (self.root / 'segment_000002.mf4').unlink()
        (self.root / 'segment_000004.mf4').write_bytes(b'corrupt')
        (self.root / 'segment_000005.mf4').write_bytes(b'orphan')
        (self.root / 'segment_000006.open.mf4').write_bytes(b'open')
        result = inspect(self.root)
        self.assertEqual(result['metadata_status'], 'INCOMPLETE')
        self.assertEqual(result['scan']['sequence_gaps'], [(0, 2), (2, 4)])
        self.assertEqual(result['scan']['missing'], ['segment_000002.mf4'])
        self.assertEqual(result['scan']['checksum_mismatch'], ['segment_000004.mf4'])
        self.assertEqual(result['scan']['orphan'], ['segment_000005.mf4'])
        self.assertEqual(result['scan']['open'], ['segment_000006.open.mf4'])

    def test_explicit_loss_and_unfinalized(self):
        self.write_status('OPEN', 1)
        self.assertEqual(inspect(self.root)['metadata_status'], 'OPEN')
        self.manifest['recording_outcome'] = {'status': 'INCOMPLETE', 'loss_spans': {'capture': {'first_ns': 1, 'last_ns': 2, 'windows': 1}}}
        self.write_manifest()
        result = inspect(self.root)
        self.assertEqual(result['metadata_status'], 'INCOMPLETE')
        self.assertEqual(result['explicit_loss_spans']['capture']['windows'], 1)

    def test_dataset_and_plan_hash_integrity(self):
        data = b'{"fixture":true}'
        digest = sha256(data).hexdigest()
        path = self.root / f'dataset-{digest}.json'
        plan = json.dumps({'revision_references': {digest: 1}}).encode()
        (self.root / 'segment_000000.plan.json').write_bytes(plan)
        self.manifest['segments'][0]['plan_sha256'] = sha256(plan).hexdigest()
        self.write_manifest()
        self.assertEqual(inspect(self.root)['datasets'][digest], 'INVALID_OR_MISSING')
        path.write_bytes(data)
        result = inspect(self.root)
        self.assertEqual(result['datasets'][digest], 'VERIFIED_JSON_BYTES')
        self.assertEqual(result['calibration']['status'], 'BLOCKED_NO_CATALOG')
        path.write_bytes(b'corrupt')
        self.assertEqual(inspect(self.root)['metadata_status'], 'INCOMPLETE')
        (self.root / 'segment_000000.plan.json').write_bytes(b'changed')
        self.assertEqual(inspect(self.root)['scan']['checksum_mismatch'], ['segment_000000.mf4'])

    def test_retention_uses_existing_eviction_semantics(self):
        self.segment(2)
        self.manifest['retention'] = {'evicted_segments': 1, 'events': {}}
        self.write_manifest()
        self.write_status('COMPLETE', 2)
        self.assertEqual(inspect(self.root)['metadata_status'], 'COMPLETE')
        self.manifest['retention']['evicted_segments'] = 0
        self.write_manifest()
        self.assertEqual(inspect(self.root)['metadata_status'], 'INCOMPLETE')
        self.assertIn('retention_sequence', inspect(self.root)['scan'])

    def test_duplicate_manifest_rejected(self):
        self.manifest['segments'].append(self.manifest['segments'][0])
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            inspect(self.root)
