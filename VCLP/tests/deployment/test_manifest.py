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
        from services.deployment.manifest import DeploymentManifest
        for invalid in (7, str(UUID(int=0))):
            with self.assertRaises(ValueError):
                DeploymentManifest.parse(json.dumps(manifest | {"project_id": invalid}).encode())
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

    def test_previous_good_and_uncertain_activation_survive_reopen(self):
        from services.deployment.local import LocalDeployment
        from services.deployment.manifest import DeploymentManifest

        def bundle(marker):
            ref = "sha256:" + sha256(marker).hexdigest()
            return json.dumps({"deployment_id": ref, "project_id": str(UUID(int=1)),
                               "variant_id": str(UUID(int=2)), "catalog_hash": ref,
                               "hardware_profile": "VCLP-P1",
                               "components": {"Linux": {"image": ref, "apps": []}},
                               "dataset": ref, "logging": ref, "resources": ref,
                               "abi": {"major": 1, "minor": 0}}).encode()

        class Runtime:
            reject = False
            partial = False
            current = None

            def prepare(self, manifest):
                if self.reject:
                    raise RuntimeError("prepare rejected")
                return manifest

            def activate_at_boundary(self, manifest):
                self.current = manifest

            def verify(self, manifest):
                return self.current == manifest and not self.partial

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "deployment.json"
            runtime = Runtime()
            policy = dict(runtime=runtime, authorize=lambda actor, *_: actor == "owner",
                          admit=lambda actor, raw: DeploymentManifest.parse(raw))
            control = LocalDeployment(path, **policy)
            a, b = bundle(b"a"), bundle(b"b")
            first = control.activate("owner", a)
            with self.assertRaises(PermissionError):
                control.activate("visitor", b)
            runtime.reject = True
            with self.assertRaisesRegex(RuntimeError, "prepare rejected"):
                control.activate("owner", b)
            self.assertEqual(control.status()["active"], first)
            runtime.reject = False
            second = control.activate("owner", b)
            self.assertEqual(control.status()["previous_good"], first)
            self.assertEqual(control.rollback("owner", a), first)
            self.assertEqual(control.status()["previous_good"], second)
            runtime.partial = True
            with self.assertRaisesRegex(RuntimeError, "verification failed"):
                control.activate("owner", b)
            control = LocalDeployment(path, **policy)
            self.assertEqual(control.status()["state"], "IN_DOUBT")
            self.assertEqual(control.status()["active"], first)
            with self.assertRaisesRegex(RuntimeError, "reconciliation"):
                control.rollback("owner", b)
