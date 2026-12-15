from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

from services.deployment.manifest import DeploymentManifest, admit_deployment
from services.deployment.staging import ComponentStaging


class ManifestNegativeTests(unittest.TestCase):
    def setUp(self):
        self.digest = sha256(b'abcdef').hexdigest()
        ref = 'sha256:' + self.digest
        self.manifest = dict(deployment_id=ref, project_id=str(UUID(int=1)), variant_id=str(UUID(int=2)),
                             catalog_hash=ref, hardware_profile='VCLP-P1',
                             components={'Linux': {'image': ref, 'apps': [ref]}},
                             dataset=ref, logging=ref, resources=ref, abi={'major': 1, 'minor': 1})

    def raw(self, **overrides):
        return json.dumps(self.manifest | overrides).encode('ascii')

    def test_manifest_admission_positive(self):
        parsed = DeploymentManifest.parse(self.raw())
        self.assertEqual((parsed.identity, parsed.abi, parsed.catalog), (self.digest, (1, 1), self.digest))
        self.assertEqual(set(parsed.references()), {self.digest})

    def test_duplicate_nested_keys(self):
        raw = self.raw().replace(b'"minor": 1', b'"minor": 1, "minor": 0')
        with self.assertRaisesRegex(ValueError, 'duplicate manifest key'):
            DeploymentManifest.parse(raw)

    def test_invalid_abi_types_and_ranges(self):
        for value in (True, -1, 65536, 1.0, '1', None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'ABI'):
                DeploymentManifest.parse(self.raw(abi={'major': 1, 'minor': value}))

    def test_missing_and_noncanonical_catalog(self):
        raw = dict(self.manifest)
        del raw['catalog_hash']
        with self.assertRaisesRegex(ValueError, 'manifest fields'):
            DeploymentManifest.parse(json.dumps(raw).encode())
        for value in ('sha256:' + 'A' * 64, self.digest, '../catalog', None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'SHA-256'):
                DeploymentManifest.parse(self.raw(catalog_hash=value))

    def test_invalid_component_groups(self):
        ref = 'sha256:' + self.digest
        for groups in ({}, {'RT_C': {'firmware': ref, 'apps': []}},
                       {'RT_A': {'image': ref, 'apps': []}}, {'Linux': {'image': ref, 'apps': [ref, ref]}},
                       {'Linux': {'image': ref, 'apps': ref}}):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                DeploymentManifest.parse(self.raw(components=groups))

    def test_input_bound(self):
        for raw in ('not bytes', b' ' * (1024 * 1024 + 1)):
            with self.assertRaisesRegex(ValueError, 'parser bound'):
                DeploymentManifest.parse(raw)

    @unittest.skipUnless(hasattr(os, 'O_DIRECTORY'), 'POSIX staging sync required')
    def test_staging_corruption_resume_and_readmission(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage = ComponentStaging(root / 'stage', {self.digest: 6}, chunk_limit=3)
            policy = dict(actor='owner', authorize=lambda *_: True, hardware='VCLP-P1',
                          catalog=self.digest, abi=(1, 1), staging=stage,
                          verify_bundle=lambda *_: True, admit_resources=lambda *_: True)
            stage.upload_chunk(self.digest, 0, b'abc')
            self.assertEqual(stage.status(self.digest)['state'], 'STAGED')
            with self.assertRaisesRegex(ValueError, 'incomplete'):
                admit_deployment(self.raw(), **policy)
            stage.upload_chunk(self.digest, 3, b'xxx')
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                admit_deployment(self.raw(), **policy)
            self.assertEqual(stage.status(self.digest)['state'], 'MISSING')
            self.assertEqual(stage.upload_chunk(self.digest, 0, b'abc'), 3)
            self.assertEqual(stage.upload_chunk(self.digest, 0, b'abc'), 3)
            with self.assertRaisesRegex(ValueError, 'conflicts'):
                stage.upload_chunk(self.digest, 0, b'xxx')
            stage.upload_chunk(self.digest, 3, b'def')
            self.assertEqual(admit_deployment(self.raw(), **policy).identity, self.digest)
            verified = stage.root / self.digest
            self.assertEqual(verified.read_bytes(), b'abcdef')
            with self.assertRaisesRegex(ValueError, 'conflicts'):
                stage.upload_chunk(self.digest, 3, b'xxx')
            self.assertEqual(verified.read_bytes(), b'abcdef')
            verified.write_bytes(b'abcxxx')
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                admit_deployment(self.raw(), **policy)
            self.assertEqual(verified.read_bytes(), b'abcxxx')

    def test_unadmitted_paths_do_not_touch_outside_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root / 'outside'
            outside.write_bytes(b'unchanged')
            stage = ComponentStaging(root / 'stage', {self.digest: 6})
            for invalid in ('../outside', str(outside), 'a' * 64):
                with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, 'outside'):
                    stage.upload_chunk(invalid, 0, b'bad')
            self.assertEqual(outside.read_bytes(), b'unchanged')
            self.assertEqual(list(stage.root.iterdir()), [])
