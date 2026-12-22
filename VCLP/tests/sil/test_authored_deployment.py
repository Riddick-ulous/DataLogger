"""Existing deployment transaction semantics with two trusted authored revisions."""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
from multiprocessing import get_context
from os import environ, getpid, kill
from pathlib import Path
from shutil import copytree
from signal import SIGKILL
from struct import unpack
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID

from mdfreader import Mdf

from engineering.common.native_deployment import EngineeringDeployment
from engineering.sysadmin.project import build
from engineering.sysadmin.project_process import verify_local_project
from engineering.network.client import RemoteError
from services.mdf.segment_writer import SegmentWriter, Window
from services.measurement.acquisition import AcquisitionManager
from simulation.virtual_ecu.authored_deployment import (
    AuthoredDeployment, AuthoredOwnerPipe, process_start, serve_authored_owner,
)
from simulation.virtual_ecu.authored_nodes import AuthoredPeer, open_authored_node
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.reference_network import ReferenceControls, connect, remote_engineering, stage_bundle
from simulation.virtual_ecu.reference_sil import authorized

MS = 1_000_000


def driver(participants, project, manifest):
    model = VirtualECU(13)
    model.boot()
    for node, participant in participants.items():
        model.nodes[node].boot_id = participant.boot
    peer = AuthoredPeer(model, 1, 2, project.catalog, manifest.identity, project.descriptor['placement'])
    def step(now):
        model.run_until(now)
        participants[1].receive(0, 801, bytes.fromhex('0004000000000000'), 0, now)
        local = participants[1].advance(now)
        peer.publish(local)
        peer.update(participants[2])
        return local + participants[2].advance(now)

    return step


def probe(participants, project, manifest):
    step = driver(participants, project, manifest)
    for now in range(20 * MS, 61 * MS, 20 * MS):
        rows = step(now)
    return rows


def fixtures(root):
    fixture = root / 'fixture'
    copytree('examples/sn01_distributed', fixture)
    source = fixture / 'project.json'
    entries, blobs = [], {}
    for stock in (1., 2.):
        spec = json.loads(source.read_bytes())
        spec['applications'][2]['parameters'][0]['initial'] = stock
        source.write_text(json.dumps(spec))
        plan = build(source, plan_only=True, distributed_plan=True)['plan']
        path = Path(build(source, placement_plan=plan)['manifest'])
        manifest, project, _ = verify_local_project(path)
        entries.append((manifest, path, path.read_bytes(), project.dataset.identity))
        for digest in {*manifest.references(), manifest.catalog}:
            blobs[digest] = (path.parent / digest).read_bytes()

    a, b = entries
    profile = {'manifest_digests': [sha256(item[2]).hexdigest() for item in entries],
               'components': {digest: len(data) for digest, data in blobs.items()},
               'catalog': a[0].catalog, 'hardware': a[0].hardware, 'abi': a[0].abi}
    return entries, blobs, profile


class AuthoredDeploymentTest(TestCase):
    def test_supervisor_sigkill_cold_restores_previous_good_with_fresh_boots(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            entries, blobs, profile = fixtures(root)
            a, b = entries
            trusted = [(entry[0].identity, entry[1]) for entry in entries]
            receipt = root / 'receipt.json'
            coordinator_root = root / 'deployment'
            coordinator_root.mkdir()

            def coordinator(runtime):
                return EngineeringDeployment(coordinator_root, profile, runtime, 'operator', authorized,
                                             runtime=runtime, extra_references=(a[0].catalog,))

            with supervisor_process(trusted, receipt, crash_generation=2) as (first, owner):
                service = coordinator(owner)
                for entry in entries:
                    for digest, status in service.transfer_status(entry[2]).items():
                        for offset in range(status['received'], len(blobs[digest]), 64 * 1024):
                            service.upload(entry[2], digest, offset, blobs[digest][offset:offset + 64 * 1024])
                service.session.activate_deployment(a[2])
                previous = service.readback()
                with self.assertRaises((EOFError, ConnectionError)):
                    service.session.activate_deployment(b[2])
                first.join(5)
                self.assertEqual(first.exitcode, -SIGKILL)
                first_pid = first.pid
                uncertain = service.session.deployment()
                self.assertEqual((uncertain['state'], uncertain['active'], uncertain['target']),
                                 ('IN_DOUBT', a[0].identity, b[0].identity))
            old = json.loads(receipt.read_bytes())
            self.assertEqual((old['generation'], old['deployment']), (2, b[0].identity))
            deadline = monotonic() + 5
            while any(process_start(item['pid']) == item['start_ticks'] for item in old['processes'].values()):
                self.assertLess(monotonic(), deadline, 'Native worker still owns the old runtime')
                sleep(.01)
            with supervisor_process(trusted, receipt) as (second, owner):
                service = coordinator(owner)
                with self.assertRaisesRegex(RuntimeError, 'incarnation changed'):
                    service.session.reconcile_deployment(b[2])
                incomplete = old | {'processes': {'1': old['processes']['1']}}
                receipt.write_text(json.dumps(incomplete))
                with self.assertRaisesRegex(RuntimeError, 'Cannot establish retired supervisor'):
                    service.deployment.recover_restarted_owner('operator', a[2])
                self.assertEqual(service.session.deployment(), uncertain)
                receipt.write_text(json.dumps(old))
                with self.assertRaises(PermissionError):
                    service.deployment.recover_restarted_owner('reader', a[2])
                service.deployment.recover_restarted_owner('operator', a[2])
                restored = service.readback()
                state = service.session.deployment()
                self.assertEqual((restored['selector'], restored['generation'], state['state']),
                                 (a[0].identity, 3, 'COMMITTED'))
                self.assertEqual([row['bits'] for row in previous['values']], [row['bits'] for row in restored['values']])
                new_boots = {row['boot'] for row in restored['values']}
                self.assertTrue(new_boots.isdisjoint(old['boots'].values()))
                self.assertEqual({row['dataset'] for row in restored['values']}, {a[3]})
                if target := environ.get('VCLP_AUTHORED_SUPERVISOR_EVIDENCE'):
                    Path(target).write_text(json.dumps({'old_supervisor_pid': first_pid,
                                                        'new_supervisor_pid': second.pid,
                                                        'retired_receipt': old, 'failed_state': uncertain,
                                                        'restored_state': state, 'native_readback': restored},
                                                       indent=2) + '\n')

    def test_trusted_rollback_and_uncertain_split_activation(self):
        with TemporaryDirectory() as directory, ExitStack() as owners:
            root = Path(directory)
            entries, blobs, profile = fixtures(root)
            a, b = entries
            authorize = lambda actor, action, resource: actor == 'operator'
            runtime = AuthoredDeployment([(entry[0].identity, entry[1]) for entry in entries],
                                         anchor_ns=20 * MS, probe=probe)
            owners.callback(runtime.close)
            deployment = root / 'deployment'
            deployment.mkdir()

            def session():
                return EngineeringDeployment(deployment, profile, runtime, 'operator', authorize,
                                             runtime=runtime, extra_references=(a[0].catalog,))

            service = session()
            for item in entries:
                raw = item[2]
                for digest, status in service.transfer_status(raw).items():
                    for offset in range(status['received'], len(blobs[digest]), 64 * 1024):
                        service.upload(raw, digest, offset, blobs[digest][offset:offset + 64 * 1024])
                self.assertEqual(service.session.validate_deployment(raw), item[0].identity)

            transitions = []

            def observed(entry, expected, generation):
                state = service.session.deployment()
                self.assertEqual((state['active'], state['active_generation'], state['state']),
                                 (entry[0].identity, generation, 'COMMITTED'))
                readback = service.readback()
                self.assertEqual((readback['selector'], readback['generation']), (entry[0].identity, generation))
                self.assertEqual({value['dataset'] for value in readback['values']}, {entry[3]})
                consumer, = [value for value in readback['values'] if value['task'] == 12]
                actual, = unpack('<d', consumer['bits'].to_bytes(8, 'little'))
                self.assertEqual(actual, expected)
                transitions.append(dict(state, output=actual, dataset=entry[3],
                                        participants={node: {'pid': owner.process.pid, 'boot': owner.boot}
                                                      for node, owner in runtime.participants.items()}))

            service.session.activate_deployment(a[2])
            observed(a, 11., 1)
            service.session.activate_deployment(b[2])
            observed(b, 12., 2)
            self.assertEqual(service.session.deployment()['previous_good_manifest_sha256'],
                             sha256(a[2]).hexdigest())
            service.session.rollback_deployment(a[2])
            observed(a, 11., 3)

            real_activate = runtime.activate_at_boundary

            def lose_ack(prepared):
                real_activate(prepared)
                raise RuntimeError('injected lost activation acknowledgement')

            with patch.object(runtime, 'activate_at_boundary', lose_ack):
                with self.assertRaisesRegex(RuntimeError, 'lost activation acknowledgement'):
                    service.session.activate_deployment(b[2])
            self.assertEqual(service.session.deployment()['state'], 'IN_DOUBT')
            service = session()
            with self.assertRaisesRegex(RuntimeError, 'requires reconciliation'):
                service.session.activate_deployment(b[2])
            service.session.reconcile_deployment(b[2])
            observed(b, 12., 4)

            with patch.object(runtime, 'prepare', side_effect=ValueError('injected preparation failure')):
                with self.assertRaisesRegex(ValueError, 'preparation failure'):
                    service.session.rollback_deployment(a[2])
            self.assertEqual(service.session.deployment()['active_generation'], 4)
            self.assertTrue(all(owner.deployment_generation() == 4 for owner in runtime.participants.values()))

            def lose_second(path, node, *args, **kwargs):
                if node == 2:
                    raise RuntimeError('injected failure before starting RT-B')
                return open_authored_node(path, node, *args, **kwargs)

            with patch('simulation.virtual_ecu.authored_deployment.open_authored_node', lose_second):
                with self.assertRaisesRegex(RuntimeError, 'before starting RT-B'):
                    service.session.rollback_deployment(a[2])
            uncertain = service.session.deployment()
            self.assertEqual((uncertain['state'], uncertain['active'], uncertain['target']),
                             ('IN_DOUBT', b[0].identity, a[0].identity))
            self.assertEqual(runtime.participants[1].deployment_generation(), 5)
            self.assertEqual(set(runtime.participants), {1})
            with self.assertRaisesRegex(RuntimeError, 'verification failed'):
                session().session.reconcile_deployment(a[2])
            self.assertEqual(session().session.deployment(), uncertain)
            if evidence := environ.get('VCLP_AUTHORED_DEPLOY_EVIDENCE'):
                Path(evidence).write_text(json.dumps({'transitions': transitions, 'partial': uncertain},
                                                      indent=2) + '\n')

    def test_system_sigkill_reconciles_using_surviving_authored_nodes(self):
        with TemporaryDirectory() as directory, ExitStack() as owners:
            root = Path(directory)
            entries, blobs, profile = fixtures(root)
            a, b = entries
            manifest, project, _ = verify_local_project(a[1])
            system = VirtualECU(19)
            system.boot()
            service_root = root / 'deployment'
            service_root.mkdir()
            committed = Event()
            recording = root / 'recording-a'
            slots = {project.catalog.handle(row['object_id']).index: row['name']
                     for row in json.loads(project.catalog.export())['objects']}
            writer = SegmentWriter(recording, slots, catalog=project.catalog,
                                   datasets=(project.dataset,), dataset_group=UUID(int=19),
                                   stage_hook=lambda stage: committed.set() if stage == 'after_manifest_replace' else None,
                                   session_context={'boot': system.nodes[0].boot_id, 'started_ns': 0,
                                                    'catalog_generation': 1, 'deployment': manifest.identity})
            owners.callback(lambda: None if writer.closed else writer.close())

            step = None

            def record_initial(participants, project, manifest):
                nonlocal step
                step = driver(participants, project, manifest)
                for now in range(20 * MS, 61 * MS, 20 * MS):
                    rows = step(now)
                if participants[1].deployment_generation() == 1:
                    if not writer.submit(Window(rows, end_ns=60 * MS)):
                        raise RuntimeError('Initial authored recording window rejected')

            runtime = AuthoredDeployment([(entry[0].identity, entry[1]) for entry in entries],
                                         anchor_ns=20 * MS, probe=record_initial,
                                         receipt_path=root / 'participant-receipt.json')
            owners.callback(runtime.close)
            ctx = get_context('spawn')
            management, supervisor = ctx.Pipe()
            thread = Thread(target=serve_authored_owner, args=(supervisor, runtime), daemon=True)
            thread.start()
            owners.callback(thread.join, 10)
            owners.callback(management.close)
            from types import SimpleNamespace
            with system_process(ctx, management, service_root, profile, a[1], system) as (first, endpoint, keys):
                client, _ = connect(endpoint, keys, 'operator')
                with client:
                    package = SimpleNamespace(blobs=blobs)
                    for item in entries:
                        # Both manifests reference their own immutable artifacts.
                        package.blobs = {digest: blobs[digest] for digest in {*item[0].references(), item[0].catalog}}
                        stage_bundle(client, package, item[2].decode())
                    state = client.call('deploy-activate', manifest=a[2].decode(), expected_generation=0)['status']
                    self.assertEqual((state['active'], state['active_generation']), (a[0].identity, 1))
            self.assertTrue(committed.wait(5))
            mdf_file = recording / 'segment_000000.mf4'
            digest = sha256(mdf_file.read_bytes()).hexdigest()
            self.assertEqual(list(Mdf(str(mdf_file)).get_channel_data('Relay.Consumer')), [11.])
            self.assertFalse(writer.closed)

            with system_process(ctx, management, service_root, profile, a[1], system, crash=True) as (dead, endpoint, keys):
                killed_pid = dead.pid
                client, _ = connect(endpoint, keys, 'operator')
                with client, self.assertRaises(ConnectionError):
                    client.call('deploy-activate', manifest=b[2].decode(), expected_generation=1)
                dead.join(5)
                self.assertEqual(dead.exitcode, -SIGKILL)

            pending = json.loads((service_root / 'state.json').read_bytes())
            self.assertEqual((pending['state'], pending['active'], pending['target']),
                             ('IN_DOUBT', a[0].identity, b[0].identity))
            persisted = json.loads((root / 'participant-receipt.json').read_bytes())
            self.assertEqual((persisted['deployment'], persisted['generation']), (b[0].identity, 2))
            surviving = {node: (owner.process.pid, owner.boot) for node, owner in runtime.participants.items()}
            # The logical dispatch owner can continue while System is absent.
            b_owner = runtime.participants[2]
            prior_commit = next(row.commit for row in b_owner.publication_snapshot() if row.task == 12)
            for now in (80 * MS, 100 * MS):
                rows = step(now)
            advanced = next(row for row in rows if row.task == 12)
            self.assertEqual(advanced.commit, prior_commit + 1)
            self.assertEqual(advanced.parameter_revision.hex(), b[3])

            system.schedule_fault(system.now_ns, 0, 'reboot')
            system.run_until(system.now_ns)
            with system_process(ctx, management, service_root, profile, a[1], system) as (restarted, endpoint, keys):
                restarted_pid = restarted.pid
                self.assertNotEqual(killed_pid, restarted_pid)
                client, _ = connect(endpoint, keys, 'operator')
                with client:
                    state = client.call('deploy-verify', manifest=b[2].decode(), expected_generation=1)['status']
                    self.assertEqual((state['active'], state['active_generation'], state['previous_good']),
                                     (b[0].identity, 2, a[0].identity))
                    self.assertEqual({node: (owner.process.pid, owner.boot)
                                      for node, owner in runtime.participants.items()}, surviving)
                    candidate = client.call('deploy-readback')
                    self.assertIn(advanced.commit, [row['commit'] for row in candidate['values'] if row['task'] == 12])
                    state = client.call('deploy-rollback', manifest=a[2].decode(), expected_generation=2)['status']
                    self.assertEqual((state['active'], state['active_generation']), (a[0].identity, 3))
                    fresh = client.call('deploy-readback')
                    consumer, = [value for value in fresh['values'] if value['task'] == 12]
                    self.assertEqual((fresh['generation'], consumer['dataset']), (3, a[3]))
                    self.assertEqual(unpack('<d', consumer['bits'].to_bytes(8, 'little')), (11.,))
            self.assertEqual(sha256(mdf_file.read_bytes()).hexdigest(), digest)
            self.assertEqual(json.loads((recording / 'manifest.json').read_bytes())['context']['deployment'], a[0].identity)

            with system_process(ctx, management, service_root, profile, a[1], system, crash=True) as (dead, endpoint, keys):
                client, _ = connect(endpoint, keys, 'operator')
                with client, self.assertRaises(ConnectionError):
                    client.call('deploy-activate', manifest=b[2].decode(), expected_generation=3)
                dead.join(5)
                self.assertEqual(dead.exitcode, -SIGKILL)
            old = runtime.participants[2]
            old.process.kill()
            self.assertEqual(old.process.wait(5), -SIGKILL)
            with open_authored_node(b[1], 2, UUID(int=727).hex, 20 * MS, deployment_generation=4) as replacement:
                runtime.participants[2] = replacement
                system.schedule_fault(system.now_ns, 0, 'reboot')
                system.run_until(system.now_ns)
                with system_process(ctx, management, service_root, profile, a[1], system) as (_, endpoint, keys):
                    client, _ = connect(endpoint, keys, 'operator')
                    with client, self.assertRaisesRegex(RemoteError, 'verification failed'):
                        client.call('deploy-verify', manifest=b[2].decode(), expected_generation=3)
            final = json.loads((service_root / 'state.json').read_bytes())
            self.assertEqual((final['state'], final['active_generation']), ('IN_DOUBT', 3))
            self.assertEqual(writer.close()['status'], 'COMPLETE')
            if target := environ.get('VCLP_AUTHORED_SYSTEM_RECOVERY_EVIDENCE'):
                Path(target).write_text(json.dumps({'system_pids': [killed_pid, restarted_pid],
                                                    'surviving_rt': surviving, 'receipt': persisted,
                                                    'rt_b_commits_during_system_loss': [prior_commit, advanced.commit],
                                                    'after_kill': pending, 'after_rt_replacement': final,
                                                    'preserved_mdf_sha256': digest}, indent=2) + '\n')


def run_supervisor(pipe, trusted, receipt, crash_generation):
    def verify(participants, project, manifest):
        probe(participants, project, manifest)
        if participants[1].deployment_generation() == crash_generation:
            kill(getpid(), SIGKILL)

    runtime = AuthoredDeployment(trusted, anchor_ns=20 * MS, probe=verify, receipt_path=receipt)
    try:
        serve_authored_owner(pipe, runtime)
    finally:
        runtime.close()


@contextmanager
def supervisor_process(trusted, receipt, crash_generation=None):
    ctx = get_context('spawn')
    management, supervisor = ctx.Pipe()
    process = ctx.Process(target=run_supervisor, args=(supervisor, trusted, receipt, crash_generation))
    process.start()
    supervisor.close()
    try:
        with management:
            yield process, AuthoredOwnerPipe(management)
    finally:
        process.join(5)
        if process.is_alive():
            process.kill()
        process.join()
        process.close()


def run_system(started, pipe, root, profile, catalog_source, model, crash):
    class FaultBoundary(AuthoredOwnerPipe):
        def activate_at_boundary(self, manifest):
            super().activate_at_boundary(manifest)
            if crash:
                kill(getpid(), SIGKILL)

    with pipe:
        _, project, _ = verify_local_project(catalog_source)
        runtime = FaultBoundary(pipe)
        service = EngineeringDeployment(root, profile, runtime, 'operator', authorized,
                                        runtime=runtime, extra_references=(project.catalog.sha256,))
        controls = ReferenceControls(AcquisitionManager((model.nodes[0].boot_id, 1), (), authorized),
                                     {}, None, ())
        with remote_engineering(controls, root, model, service, project.catalog, 1) as (loop, endpoint, keys, _):
            started.send((endpoint, keys))
            started.close()
            loop.run_forever()


@contextmanager
def system_process(ctx, owner, root, profile, catalog_source, model, crash=False):
    ready, start = ctx.Pipe(duplex=False)
    process = ctx.Process(target=run_system, args=(start, owner, root, profile, catalog_source, model, crash))
    process.start()
    start.close()
    try:
        if not ready.poll(10):
            raise RuntimeError('Authored System owner did not open Engineering endpoint')
        yield process, *ready.recv()
    finally:
        ready.close()
        if process.is_alive():
            process.terminate()
            process.join(5)
        if process.is_alive():
            process.kill()
        process.join()
        process.close()
