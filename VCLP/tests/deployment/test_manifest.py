from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

from services.deployment.manifest import admit_deployment
from services.deployment.staging import ComponentStaging


class ManifestAdmission(unittest.TestCase):
    def test_requires_authority_compatibility_and_verified_components(self):
        digest = sha256(b"component").hexdigest()
        ref = "sha256:" + digest
        manifest = {"deployment_id": ref, "project_id": str(UUID(int=1)),
                    "variant_id": str(UUID(int=2)), "catalog_hash": ref,
                    "hardware_profile": "VCLP-P1", "components": {
                        "Linux": {"image": ref, "apps": [ref]}},
                    "dataset": ref, "logging": ref, "resources": ref,
                    "abi": {"major": 1, "minor": 1}}
        raw = json.dumps(manifest).encode()
        with tempfile.TemporaryDirectory() as directory:
            stage = ComponentStaging(Path(directory), {digest: 9})
            stage.upload_chunk(digest, 0, b"comp")
            policy = dict(actor="alice", authorize=lambda actor, *_: actor == "alice",
                          hardware="VCLP-P1", catalog=digest, abi=(1, 1),
                          staging=stage, verify_bundle=lambda *_: True,
                          admit_resources=lambda m, paths: len(paths) == 1)
            with self.assertRaises(PermissionError):
                admit_deployment(raw, **(policy | {"actor": "viewer"}))
            with self.assertRaisesRegex(ValueError, "incompatible"):
                admit_deployment(raw, **(policy | {"abi": (1, 0)}))
            with self.assertRaises(PermissionError):
                admit_deployment(raw, **(policy | {"verify_bundle": lambda *_: False}))
            with self.assertRaisesRegex(ValueError, "incomplete"):
                admit_deployment(raw, **policy)
            stage.upload_chunk(digest, 4, b"onent")
            with self.assertRaisesRegex(ValueError, "resources"):
                admit_deployment(raw, **(policy | {"admit_resources": lambda *_: False}))
            self.assertEqual(admit_deployment(raw, **policy).identity, digest)
