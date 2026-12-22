from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID
from ci.inspect_bundle import inspect


class BundleInspectorTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / 'manifest.json'
        self.hashes = {name: sha256(name.encode()).hexdigest()
                       for name in ('dataset', 'logging', 'resources', 'image', 'app', 'catalog', 'identity')}
        for name in ('dataset', 'logging', 'resources', 'image', 'app'):
            (self.root / self.hashes[name]).write_bytes(name.encode())
        ref = lambda name: 'sha256:' + self.hashes[name]
        self.manifest = dict(deployment_id=ref('identity'), project_id=str(UUID(int=1)), variant_id=str(UUID(int=2)),
                             catalog_hash=ref('catalog'), hardware_profile='P1', abi={'major': 1, 'minor': 2},
                             components={'Linux': {'image': ref('image'), 'apps': [ref('app')]}},
                             dataset=ref('dataset'), logging=ref('logging'), resources=ref('resources'))
        self.path.write_text(json.dumps(self.manifest))

    def test_complete_references_and_no_writes(self):
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        result = inspect(self.path)
        self.assertEqual(result['inspection_status'], 'REFERENCES_VERIFIED')
        self.assertEqual(result['admission'], 'NOT_EVALUATED')
        self.assertEqual(result['resource_declaration'], 'VERIFIED_BYTES')
        self.assertEqual(result['artifacts'][self.hashes['catalog']]['status'], 'REFERENCE_ONLY')
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_catalog_explicit_requirement(self):
        self.assertEqual(inspect(self.path, require_catalog=True)['inspection_status'], 'INCOMPLETE')
        (self.root / self.hashes['catalog']).write_bytes(b'catalog')
        self.assertEqual(inspect(self.path, require_catalog=True)['inspection_status'], 'REFERENCES_VERIFIED')

    def test_missing_and_corrupt(self):
        (self.root / self.hashes['resources']).unlink()
        (self.root / self.hashes['app']).write_bytes(b'bad')
        result = inspect(self.path)
        self.assertEqual(result['inspection_status'], 'INCOMPLETE')
        self.assertEqual(result['resource_declaration'], 'MISSING')
        self.assertEqual(result['artifacts'][self.hashes['app']]['status'], 'CORRUPT')

    def test_manifest_admission_rejects_malformed(self):
        self.manifest['abi']['minor'] = True
        self.path.write_text(json.dumps(self.manifest))
        with self.assertRaisesRegex(ValueError, 'ABI'):
            inspect(self.path)

    def test_symlink_artifact_is_not_followed(self):
        path = self.root / self.hashes['app']
        path.unlink()
        try:
            path.symlink_to(self.root / self.hashes['image'])
        except OSError:
            self.skipTest('symlink not available')
        self.assertEqual(inspect(self.path)['artifacts'][self.hashes['app']]['status'], 'UNSAFE')
