"""Functional local-owner tests; no target or privileged network operations."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from services.deployment.bench_owner import BenchStaging, exclusive_bench_owner, open_ram_owner
from services.deployment.staging import ComponentStaging


class BenchOwnerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.registry = self.root / 'identity.json'
        self.registry.write_text('{}')

    def test_same_directory_fenced(self):
        other = self.root / 'other.json'
        other.write_text('{}')
        with exclusive_bench_owner(self.registry):
            with self.assertRaises(RuntimeError):
                with exclusive_bench_owner(other):
                    self.fail('second owner entered')

    def test_process_contention_and_exit_recovery(self):
        source = ('import sys; from services.deployment.bench_owner import exclusive_bench_owner\n'
                  'with exclusive_bench_owner(sys.argv[1]):\n'
                  ' print("LOCKED", flush=True); sys.stdin.read()\n')
        process = subprocess.Popen([sys.executable, '-u', '-c', source, str(self.registry)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True)
        try:
            self.assertEqual(process.stdout.readline().strip(), 'LOCKED')
            with self.assertRaises(RuntimeError):
                with exclusive_bench_owner(self.registry):
                    self.fail('second owner entered')
            process.kill()
            process.wait(timeout=5)
            with exclusive_bench_owner(self.registry) as token:
                self.assertEqual(len(token), 32)
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=5)

    def test_exception_releases_lock(self):
        with self.assertRaises(ValueError):
            with exclusive_bench_owner(self.registry):
                raise ValueError('fixture failure')
        with exclusive_bench_owner(self.registry):
            self.assertTrue((self.root / '.rk3506-bench-owner.lock').is_file())

    def test_staging_preserves_linux_directory_sync(self):
        data = b'fixture component'
        digest = hashlib.sha256(data).hexdigest()
        staging = BenchStaging(self.root / 'stage', {digest: len(data)})
        with patch.object(ComponentStaging, '_sync_directory', autospec=True,
                          side_effect=ComponentStaging._sync_directory) as sync:
            staging.upload_chunk(digest, 0, data)
            self.assertEqual(staging.verify_component(digest).read_bytes(), data)
            if sys.platform != 'win32':
                self.assertEqual(sync.call_count, 2)
        staging.verify_component(digest).write_bytes(b'x' * len(data))
        with self.assertRaises(ValueError):
            staging.verify_component(digest)

    def test_owner_lifetime_and_journal(self):
        link = SimpleNamespace(target='RT-A', registry=self.registry)
        journal = self.root / 'ram.json'
        args = dict(authorize=lambda *_: False, admit=lambda *_: None)
        with open_ram_owner(self.registry, journal, link, {}, **args) as owner:
            token = owner.read_incarnation()
            self.assertEqual(owner.status()['state'], 'IDLE')
            self.assertIsInstance(owner.runtime.staging, BenchStaging)
            with self.assertRaises(RuntimeError):
                with open_ram_owner(self.registry, journal, link, {}, **args):
                    self.fail('second owner entered')
        self.assertIsNone(owner.read_incarnation())
        with self.assertRaises(RuntimeError):
            owner.admit('operator', b'fixture')
        with open_ram_owner(self.registry, journal, link, {}, **args) as reopened:
            self.assertNotEqual(token, reopened.read_incarnation())
            self.assertEqual(reopened.status()['state'], 'IDLE')

    def test_wrong_registry_rejected_before_journal(self):
        other = self.root / 'other.json'
        other.write_text('{}')
        journal = self.root / 'ram.json'
        link = SimpleNamespace(target='RT-A', registry=other)
        with self.assertRaises(ValueError):
            with open_ram_owner(self.registry, journal, link, {},
                                authorize=lambda *_: False, admit=lambda *_: None):
                self.fail('wrong registry admitted')
        self.assertFalse(journal.exists())

    def test_locked_coordinator_recovers_without_reboot(self):
        import test_physical_ram as fixture_module
        fixture = fixture_module.PhysicalTests()
        fixture.setUpClass()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.link.registry = self.registry
        def admit(actor, raw, staging):
            return fixture_module.admit_deployment(
                raw, actor=actor, authorize=fixture.authorize, hardware='VCLP-P1',
                catalog='4'*64, abi=(1, 2), staging=staging,
                verify_bundle=lambda *_: fixture.trusted,
                admit_resources=lambda *_: fixture.resources)
        def opened():
            return open_ram_owner(self.registry, fixture.journal, fixture.link,
                                  fixture.staging.components, authorize=fixture.authorize,
                                  admit=admit, wait=5, runtime_wait=5)
        with opened() as owner:
            for digest in fixture.staging.components:
                raw = fixture.staging.verify_component(digest).read_bytes()
                owner.runtime.staging.upload_chunk(digest, 0, raw)
            fixture.client.lost_ack = fixture.client.offline = True
            self.assertEqual(owner.activate_ram('operator', fixture.raw, confirmed=True)['state'],
                             'IN_DOUBT')
            first = owner.read_incarnation()
        fixture.client.offline = False
        fixture.client.ops.clear()
        with opened() as owner:
            result = owner.reconcile_ram('operator', fixture.raw)
            self.assertEqual(result['state'], 'RAM_VERIFIED')
            self.assertEqual(result['owner_at_activation'], first)
            self.assertNotEqual(result['owner_at_verification'], first)
            self.assertEqual(set(fixture.client.ops), {'status'})
            self.assertFalse(result['project_activation'])
