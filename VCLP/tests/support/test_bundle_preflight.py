from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID

from ci.inspect_bundle import inspect, load_profile
from services.deployment.manifest import DeploymentManifest, admit_deployment, compatibility_issues


class BundlePreflight(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.digest = sha256(b'component').hexdigest()
        ref = 'sha256:' + self.digest
        self.path = self.root / 'manifest.json'
        self.data = dict(deployment_id=ref, project_id=str(UUID(int=1)), variant_id=str(UUID(int=2)),
                         catalog_hash=ref, hardware_profile='P1', abi={'major': 1, 'minor': 2},
                         components={'Linux': {'image': ref, 'apps': []}},
                         dataset=ref, logging=ref, resources=ref)
        self.path.write_text(json.dumps(self.data))
        (self.root / self.digest).write_bytes(b'component')
        self.profile = dict(hardware='P1', catalog=self.digest, abi=[1, 3],
                            manifest_digests=[sha256(self.path.read_bytes()).hexdigest()],
                            components={self.digest: 9})

    def test_compatible_static_not_admitted(self):
        result = inspect(self.path, profile=self.profile)
        self.assertEqual(result['compatibility']['status'], 'NO_STATIC_MISMATCH_FOUND')
        self.assertEqual(result['diagnostics'], [])
        self.assertEqual(result['admission'], 'NOT_EVALUATED')
        self.assertEqual(result['activation'], 'NOT_RUN')

    def test_compatibility_and_admission_share_predicate(self):
        wrong = dict(hardware='P2', catalog='0'*64, abi=(2, 1))
        manifest = DeploymentManifest.parse(self.path.read_bytes())
        codes = ('HARDWARE_PROFILE_MISMATCH', 'CATALOG_MISMATCH', 'ABI_MAJOR_MISMATCH', 'ABI_MINOR_UNSUPPORTED')
        self.assertEqual(compatibility_issues(manifest, **wrong), codes)
        self.assertEqual(tuple(row['code'] for row in inspect(self.path, profile=wrong)['diagnostics']), codes)
        with self.assertRaisesRegex(ValueError, 'incompatible'):
            admit_deployment(self.path.read_bytes(), actor='fixture', authorize=lambda *_: True,
                             staging=None, verify_bundle=None, admit_resources=None, **wrong)

    def test_manifest_and_component_profile_findings(self):
        profile = self.profile | {'manifest_digests': [], 'components': {self.digest: 1}}
        result = inspect(self.path, profile=profile)
        self.assertEqual([x['code'] for x in result['diagnostics']], ['MANIFEST_NOT_LISTED', 'COMPONENT_SIZE_MISMATCH'])
        result = inspect(self.path, profile=self.profile | {'components': {}})
        self.assertEqual(result['diagnostics'][0]['code'], 'REFERENCE_NOT_LISTED')

    def test_missing_corrupt_and_bad_profile(self):
        artifact = self.root / self.digest
        artifact.write_bytes(b'bad')
        self.assertEqual(inspect(self.path, profile=self.profile)['diagnostics'][0]['code'], 'CORRUPT')
        artifact.unlink()
        self.assertEqual(inspect(self.path, profile=self.profile)['diagnostics'][0]['code'], 'MISSING')
        for profile in ({}, self.profile | {'abi': [1, True]}, self.profile | {'components': {self.digest: 0}}):
            with self.assertRaises(ValueError):
                inspect(self.path, profile=profile)
        bad = self.root / 'profile.json'
        bad.write_bytes(b' ' * (1024*1024+1))
        with self.assertRaisesRegex(ValueError, 'bound'):
            load_profile(bad)
