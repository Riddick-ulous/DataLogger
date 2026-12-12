"""Exercise ICD-09 against a live, separately compiled native owner."""
from hashlib import sha256
import json
from multiprocessing import get_all_start_methods, get_context
import os
from pathlib import Path
import signal
import subprocess
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID

from engineering.common.session import EngineeringSession
from services.deployment.local import LocalDeployment
from services.deployment.manifest import admit_deployment
from services.deployment.native import NativePublication, PrelinkedDeployment
from services.deployment.staging import ComponentStaging

BINARY = os.environ.get("VCLP_DEPLOYMENT_OWNER")


class Owner:
    def __init__(self, process):
        self.process = process
        self.interrupt = False

    def request(self, verb, candidate="-"):
        self.process.stdin.write(f"{verb} {candidate}\n")
        self.process.stdin.flush()
        return self.process.stdout.readline().strip()

    def prepare(self, candidate):
        if self.request("prepare", candidate) != "ok":
            raise ValueError("native prepare rejected")

    def activate_at_boundary(self, candidate):
        if self.request("activate", candidate) != "ok":
            raise RuntimeError("native activation failed")
        if self.interrupt:
            os.kill(os.getpid(), signal.SIGKILL)

    def prepare_failed_start_recovery(self, candidate):
        if self.request("prepare-recovery", candidate) != "ok":
            raise RuntimeError("native recovery prepare rejected")

    def recover_failed_start_at_boundary(self, candidate):
        if self.request("recover", candidate) != "ok":
            raise RuntimeError("native recovery start failed")

    def readback(self):
        fields = self.request("read").split()
        if len(fields) != 4:
            raise RuntimeError("native readback unavailable")
        candidate, generation, bits, independent = fields
        return candidate, NativePublication(int(generation), (int(bits), int(independent)))


@unittest.skipUnless(BINARY and "fork" in get_all_start_methods(),
                     "native deployment owner and fork required")
class NativeDeploymentTest(unittest.TestCase):
    def test_native_replace_restore_and_restart_status(self):
        for fail_recovery in (False, True):
            with self.subTest(fail_recovery=fail_recovery):
                self.exercise(fail_recovery)

    def exercise(self, fail_recovery):
        artifacts = {sha256(value).hexdigest(): value
                     for value in (b"A", b"BB", b"fault", b"firmware", b"dataset", b"logging", b"resources")}
        by_name = {value: digest for digest, value in artifacts.items()}
        fixed = tuple(by_name[name] for name in (b"firmware", b"dataset", b"logging", b"resources"))

        def manifest(app, minor=2):
            ref = lambda digest: "sha256:" + digest
            return json.dumps(dict(
                deployment_id=ref(sha256(b"deployment:" + app).hexdigest()),
                project_id=str(UUID(int=1)), variant_id=str(UUID(int=2)),
                catalog_hash=ref(fixed[0]), hardware_profile="VCLP-HOST",
                components={"RT_A": {"firmware": ref(fixed[0]), "apps": [ref(by_name[app])]}},
                dataset=ref(fixed[1]), logging=ref(fixed[2]), resources=ref(fixed[3]),
                abi={"major": 1, "minor": minor})).encode()

        with TemporaryDirectory() as folder, subprocess.Popen(
                [BINARY] + (["fail-recovery"] if fail_recovery else []), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as host:
            expected_exit = 0
            try:
                root = Path(folder)
                staging = ComponentStaging(root / "stage", {key: len(value) for key, value in artifacts.items()})
                for key, value in artifacts.items():
                    if value != b"BB":
                        staging.upload_chunk(key, 0, value)
                staging.upload_chunk(by_name[b"BB"], 0, b"B")
                owner = Owner(host)
                runtime = PrelinkedDeployment(owner, target="RT_A", fixed_components=fixed,
                                               candidates={by_name[name]: name.decode()[0] if name != b"fault" else "fault"
                                                           for name in (b"A", b"BB", b"fault")})
                authorize = lambda actor, *_: actor == "operator"
                policy = dict(authorize=authorize, runtime=runtime,
                              read_generation=lambda: runtime.verified_generation,
                              admit=lambda actor, raw: admit_deployment(
                                  raw, actor=actor, authorize=authorize, hardware="VCLP-HOST",
                                  catalog=fixed[0], abi=(1, 2), staging=staging,
                                  verify_bundle=lambda *_: True, admit_resources=lambda *_: True))
                path = root / "state.json"
                deploy = LocalDeployment(path, **policy)
                engineering = EngineeringSession("operator", calibration=None, authorize=authorize,
                                                 deployment_service=deploy)
                self.assertEqual(engineering.deployment()["state"], "IDLE")
                first = engineering.validate_deployment(manifest(b"A", 1))
                self.assertEqual(engineering.activate_deployment(manifest(b"A", 1)), first)
                engineering.close()
                with self.assertRaises(PermissionError):
                    engineering.deployment()
                self.assertEqual(owner.readback(), ("A", NativePublication(3, (43, 2))))
                with self.assertRaises(PermissionError):
                    deploy.activate("viewer", manifest(b"BB"))
                with self.assertRaisesRegex(ValueError, "incompatible"):
                    deploy.activate("operator", manifest(b"BB", 3))
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    deploy.activate("operator", manifest(b"BB"))
                self.assertEqual(owner.readback(), ("A", NativePublication(3, (43, 3))))
                staging.upload_chunk(by_name[b"BB"], 1, b"B")
                def interrupted_update():
                    owner.interrupt = True
                    deploy.activate("operator", manifest(b"BB"))

                context = get_context("fork")
                manager = context.Process(target=interrupted_update)
                manager.start()
                manager.join(5)
                if manager.is_alive():
                    manager.kill()
                    manager.join()
                    self.fail("management process did not reach activation barrier")
                self.assertEqual(manager.exitcode, -signal.SIGKILL)
                self.assertEqual(owner.readback(), ("B", NativePublication(4, (128, 4))))
                deploy = LocalDeployment(path, **policy)
                self.assertEqual(deploy.status()["state"], "IN_DOUBT")
                self.assertEqual(deploy.status()["active_generation"], 3)
                with self.assertRaisesRegex(ValueError, "not the pending"):
                    deploy.reconcile("operator", manifest(b"BB") + b" ")
                def restarted_management():
                    service = LocalDeployment(path, **policy)
                    session = EngineeringSession("operator", calibration=None, authorize=authorize,
                                                 deployment_service=service)
                    session.reconcile_deployment(manifest(b"BB"))

                manager = context.Process(target=restarted_management)
                manager.start()
                manager.join(5)
                if manager.is_alive():
                    manager.kill()
                    manager.join()
                    self.fail("restarted management did not reconcile")
                self.assertEqual(manager.exitcode, 0)
                second = deploy.status()["active"]
                self.assertEqual(deploy.status()["active_generation"], 4)
                self.assertEqual(deploy.status()["previous_good"], first)
                self.assertNotEqual(second, first)
                self.assertEqual(owner.readback(), ("B", NativePublication(4, (128, 6))))
                with self.assertRaisesRegex(ValueError, "differs from previous-good"):
                    deploy.rollback("operator", manifest(b"A", 1) + b" ")
                self.assertEqual(deploy.rollback("operator", manifest(b"A", 1)), first)
                self.assertEqual(owner.readback(), ("A", NativePublication(5, (43, 8))))
                deploy = LocalDeployment(path, **policy)
                self.assertEqual(deploy.status()["previous_good"], second)
                self.assertEqual(deploy.status()["active_generation"], 5)
                with self.assertRaisesRegex(RuntimeError, "native activation failed"):
                    deploy.activate("operator", manifest(b"fault"))
                self.assertEqual(owner.request("read"), "unavailable 9")
                deploy = LocalDeployment(path, **policy)
                self.assertEqual(deploy.status()["state"], "IN_DOUBT")
                self.assertEqual(deploy.status()["active_generation"], 5)
                self.assertEqual(owner.request("status"), "FAULT DEGRADED")
                if fail_recovery:
                    with self.assertRaisesRegex(RuntimeError, "recovery start failed"):
                        deploy.recover_failed_start("operator", manifest(b"A", 1))
                    self.assertEqual(owner.request("status"), "FAULT DEGRADED")
                    self.assertEqual(owner.request("read"), "unavailable 10")
                    self.assertEqual(deploy.status()["state"], "IN_DOUBT")
                    self.assertEqual(deploy.status()["active_generation"], 5)
                    host.kill()
                    expected_exit = -signal.SIGKILL
                    self.assertEqual(host.wait(timeout=5), expected_exit)
                    with subprocess.Popen([BINARY], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          text=True) as fresh:
                        try:
                            runtime.owner = Owner(fresh)
                            restarted = LocalDeployment(path, **policy)
                            with self.assertRaisesRegex(RuntimeError, "readback unavailable"):
                                restarted.reconcile("operator", manifest(b"A", 1))
                            self.assertEqual(restarted.status()["state"], "IN_DOUBT")
                        finally:
                            fresh.stdin.close()
                            self.assertEqual(fresh.wait(timeout=5), 0)
                else:
                    recovering_session = EngineeringSession("operator", calibration=None, authorize=authorize,
                                                           deployment_service=deploy)
                    self.assertEqual(recovering_session.recover_deployment(manifest(b"A", 1)), first)
                    self.assertEqual(recovering_session.deployment()["active_generation"], 7)
                    self.assertEqual(owner.request("status"), "RUNNING RUNNING")
                    self.assertEqual(owner.readback(), ("A", NativePublication(7, (43, 11))))
                    self.assertEqual(deploy.status()["active_generation"], 7)
                    self.assertEqual(deploy.status()["previous_good"], second)
            finally:
                host.stdin.close()
                self.assertEqual(host.wait(timeout=5), expected_exit)
