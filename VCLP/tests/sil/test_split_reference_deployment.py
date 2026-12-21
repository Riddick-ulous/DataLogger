"""Restart a real Engineering/System process around distributed native activation."""
from contextlib import ExitStack, contextmanager
import json
from multiprocessing import get_context
from multiprocessing.reduction import DupFd
from os import environ, fdopen, getpid, kill
from pathlib import Path
from signal import SIGKILL
from tempfile import TemporaryDirectory
import sys
from types import SimpleNamespace
import unittest

from core.catalog.catalog import Catalog
from engineering.network.client import RemoteError
from services.measurement.acquisition import AcquisitionManager
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.reference_deployment import ReferencePackage, SplitReferenceDeployment
from simulation.virtual_ecu.reference_native import NativeVehicle, open_native_node
from simulation.virtual_ecu.reference_network import ReferenceControls, connect, remote_engineering, stage_bundle
from simulation.virtual_ecu.reference_sil import authorized

BUILD = Path(environ.get('VCLP_REFERENCE_BUILD', 'build/host'))


def run_system(pipe, root, ecu, package, nodes, crash_after):
    class FaultBoundary(SplitReferenceDeployment):
        def activate_at_boundary(self, manifest):
            if crash_after == 0:
                kill(getpid(), SIGKILL)
            super().activate_at_boundary(manifest)

        def start_node(self, node):
            super().start_node(node)
            if crash_after == self.nodes.index(node) + 1:
                kill(getpid(), SIGKILL)

    with ExitStack() as ports:
        def attach(pid, commands, replies, plans):
            process = SimpleNamespace(pid=pid,
                                      stdin=ports.enter_context(fdopen(commands.detach(), 'w', buffering=1)),
                                      stdout=ports.enter_context(fdopen(replies.detach(), 'r')),
                                      poll=lambda: None)
            return NativeVehicle(process, None, plans)

        serve_system(pipe, root, ecu, package, tuple(attach(*node) for node in nodes), FaultBoundary)


def serve_system(pipe, root, ecu, package, nodes, runtime):
    catalog = Catalog.load((BUILD / 'reference.catalog.json').read_bytes(), 1)
    runtime = runtime(nodes, package)
    service = package.service(root, runtime, 'operator', authorized, runtime=runtime)
    controls = ReferenceControls(AcquisitionManager((ecu.nodes[0].boot_id, 1), (), authorized),
                                 {}, None, ())
    with remote_engineering(controls, root, ecu, service, catalog, 1) as (loop, endpoint, credentials, _):
        pipe.send((endpoint, credentials))
        pipe.close()
        loop.run_forever()


@contextmanager
def system_owner(root, ecu, package, nodes, crash=None):
    ctx = get_context('spawn')
    parent, child = ctx.Pipe(duplex=False)
    ports = [(node.process.pid, DupFd(node.process.stdin.fileno()),
              DupFd(node.process.stdout.fileno()), node.plans) for node in nodes]
    process = ctx.Process(target=run_system, args=(child, root, ecu, package, ports, crash))
    process.start()
    child.close()
    try:
        if not parent.poll(5):
            raise RuntimeError('System Node did not open its Engineering endpoint')
        yield process, *parent.recv()
    finally:
        parent.close()
        if process.is_alive():
            process.terminate()
        process.join(5)
        if process.is_alive():
            process.kill()
            process.join()
        process.close()


@unittest.skipUnless(sys.platform == 'linux' and (BUILD / 'vclp_reference_vehicle').is_file(),
                     'Linux and four-app host build required')
class SplitReferenceDeploymentTest(unittest.TestCase):
    def test_system_restarts_and_rt_incarnation_fence(self):
        evidence = []
        for crash_after, reboot_rt in ((None, False), (0, False), (1, False), (2, False), (2, True)):
            with self.subTest(crash_after=crash_after, reboot_rt=reboot_rt):
                evidence.append(self.exercise(crash_after, reboot_rt))
        if path := environ.get('VCLP_SPLIT_DEPLOY_EVIDENCE'):
            Path(path).write_text(json.dumps(evidence, indent=2) + '\n')

    def exercise(self, crash_after, reboot_rt):
        design = json.loads((BUILD / 'reference.profile.json').read_text())
        plans = design['apps']
        package = ReferencePackage(BUILD, design)
        manifest = package.raw.decode()
        ecu = VirtualECU(48)
        ecu.boot()
        with TemporaryDirectory() as root, ExitStack() as owners:
            root = Path(root) / 'deployment'

            def open_node(node):
                return owners.enter_context(open_native_node(BUILD, plans, node, ecu.nodes[node].boot_id))

            a, b = open_node(1), open_node(2)
            with self.assertRaisesRegex(ValueError, 'admitted application placement'):
                SplitReferenceDeployment((a, a), package)
            with self.assertRaisesRegex(ValueError, 'admitted application placement'):
                SplitReferenceDeployment((b, a), package)
            rt_pids = [a.process.pid, b.process.pid]
            rt_boots = [ecu.nodes[node].boot_id for node in (1, 2)]
            with system_owner(root, ecu, package, (a, b), crash_after) as (system, endpoint, keys):
                sys_pid = system.pid
                cli, device = connect(endpoint, keys, 'operator')
                with cli:
                    stage_bundle(cli, package, manifest)
                    self.assertTrue(cli.call('deploy-resource-admission', manifest=manifest)['admitted'])
                    self.assertEqual(cli.call('deploy-validate', manifest=manifest)['identity'],
                                     package.manifest.identity)
                    if crash_after is None:
                        status = cli.call('deploy-activate', manifest=manifest, expected_generation=0)['status']
                        self.assertEqual((status['state'], status['active_generation']), ('COMMITTED', 1))
                        self.assert_native_readback(cli, package)
                    else:
                        with self.assertRaises(ConnectionError):
                            cli.call('deploy-activate', manifest=manifest, expected_generation=0)
                        system.join(5)
                        self.assertEqual(system.exitcode, -SIGKILL)

            initial = json.loads((root / 'state.json').read_bytes())
            if crash_after is None:
                self.assertEqual(initial['active'], package.manifest.identity)
                self.assertEqual([node.request('deploy-commits') for node in (a, b)], ['commits 1 1'] * 2)
                return {'first_system': {'pid': sys_pid, 'boot': device['boot']},
                        'rt_pids': rt_pids, 'rt_boots': rt_boots, 'deployment': initial}
            self.assertEqual((initial['state'], initial['active'], initial['target']),
                             ('IN_DOUBT', None, package.manifest.identity))
            native_generations = [node.deployment_status()[0] for node in (a, b)]
            self.assertEqual(native_generations, [int(crash_after >= 1), int(crash_after >= 2)])
            continued = []
            for node, generation in zip((a, b), native_generations):
                if generation:
                    plan = min(node.plans, key=lambda member: member['period_ns'])
                    row, _ = node.step(plan['user_core'], plan['period_ns'])
                    self.assertEqual((row.generation, row.commit), (1, 2))
                    continued.append({'node': plan['node'], 'task': row.task, 'commit': row.commit})
            if reboot_rt:
                a.process.kill()
                self.assertEqual(a.process.wait(timeout=5), -SIGKILL)
                ecu.schedule_fault(0, 1, 'reboot')
                ecu.run_until(0)
                a = open_node(1)
            ecu.schedule_fault(0, 0, 'reboot')
            ecu.run_until(0)

            with system_owner(root, ecu, package, (a, b)) as (system, endpoint, keys):
                new_pid = system.pid
                cli, restarted = connect(endpoint, keys, 'operator')
                self.assertNotEqual(restarted['boot'], device['boot'])
                self.assertNotEqual(new_pid, sys_pid)
                with cli:
                    self.assertEqual(cli.call('deploy-status'), initial)
                    with self.assertRaisesRegex(RemoteError, 'requires reconciliation'):
                        cli.call('deploy-activate', manifest=manifest, expected_generation=0)

                    if crash_after == 2 and not reboot_rt:
                        state = cli.call('deploy-verify', manifest=manifest, expected_generation=0)['status']
                        self.assertEqual((state['state'], state['active_generation']), ('COMMITTED', 1))
                        self.assert_native_readback(cli, package)
                        with self.assertRaisesRegex(RemoteError, 'not the pending deployment'):
                            cli.call('deploy-verify', manifest=manifest, expected_generation=1)
                    else:
                        error = 'incarnation changed' if reboot_rt else 'activation verification failed'
                        with self.assertRaisesRegex(RemoteError, error):
                            cli.call('deploy-verify', manifest=manifest, expected_generation=0)
                        state = cli.call('deploy-status')
                        self.assertEqual(state, initial)
                        with self.assertRaisesRegex(RemoteError, 'readback is incomplete'):
                            cli.call('deploy-readback')

            self.assertEqual(b.process.pid, rt_pids[1])
            self.assertEqual([node.deployment_status()[0] for node in (a, b)],
                             [0, 1] if reboot_rt else native_generations)
            return {'crash_after_started_nodes': crash_after, 'rt_a_restarted': reboot_rt,
                    'first_system': {'pid': sys_pid, 'boot': device['boot'], 'exit': -SIGKILL},
                    'restarted_system': {'pid': new_pid, 'boot': restarted['boot']},
                    'rt_pids': rt_pids, 'rt_boots': rt_boots, 'continued_native_commits': continued,
                    'final_rt_pids': [a.process.pid, b.process.pid],
                    'final_rt_boots': [ecu.nodes[node].boot_id for node in (1, 2)],
                    'persisted_before_reconciliation': initial, 'final_deployment': state}

    def assert_native_readback(self, cli, package):
        readback = cli.call('deploy-readback')
        self.assertEqual((readback['selector'], readback['generation']), ('reference-split-cold-start', 1))
        self.assertEqual(tuple(app['task'] for app in readback['values']), package.tasks)
        self.assertTrue(all(app['running'] for app in readback['values']))
