"""Qualify the actual authored binaries across independently rebooted RT owners."""
import asyncio
from contextlib import ExitStack
from hashlib import sha256
from dataclasses import asdict
import json
from os import environ
from pathlib import Path
from shutil import copytree
from signal import SIGKILL
from struct import unpack
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from mdfreader import Mdf

from engineering.common.deployment_review import stage_bundle
from engineering.network.client import RemoteError
from engineering.network.project_staging import ProjectStaging
from engineering.sysadmin.project import build
from engineering.sysadmin.project_process import verify_local_project
from services.calibration.local import LocalCalibration
from services.mdf.segment_writer import SegmentWriter, Window
from services.measurement.acquisition import AcquisitionManager
from simulation.virtual_ecu.authored_nodes import AuthoredPeer, open_authored_node
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.reference_network import ReferenceControls, connect, remote_engineering

MS = 1_000_000


class AuthoredNodes(TestCase):
    def test_authored_peer_publications_restart_and_connected_readback(self):
        with TemporaryDirectory() as directory, ExitStack() as owners:
            root = Path(directory)
            fixture = root / 'fixture'
            copytree('examples/sn01_distributed', fixture)
            source = fixture / 'project.json'
            plan = build(source, plan_only=True, distributed_plan=True)['plan']
            graph = Path(plan).with_name('placement.json')
            original = graph.read_bytes()
            graph.write_bytes(original + b' ')
            with self.assertRaisesRegex(ValueError, 'Placement export'):
                build(source, placement_plan=plan)
            graph.write_bytes(original)
            self.assertEqual(sha256(original).hexdigest(), json.loads(Path(plan).read_bytes())['sha256']['placement.json'])
            bundle = build(source, placement_plan=plan)
            manifest, definition, _ = verify_local_project(bundle['manifest'])
            placement = definition.descriptor['placement']
            self.assertEqual(tuple(target for target, _, _ in manifest.components), ('RT_A', 'RT_B'))
            self.assertEqual(manifest.components[0][1:], manifest.components[1][1:])
            model = VirtualECU(13)
            model.boot()
            peer = AuthoredPeer(model, 1, 2, definition.catalog, manifest.identity, placement)
            runtimes = {}

            def start(node, time):
                owner = owners.enter_context(open_authored_node(bundle['manifest'], node, model.nodes[node].boot_id, time))
                runtimes[node] = owner
                return owner.process.pid, owner.boot

            first_a, first_b = start(1, 20 * MS), start(2, 20 * MS)
            pids = {1: [first_a], 2: [first_b]}
            from simulation.transports.virtual_can import BusProfile, VirtualCan
            from simulation.virtual_ecu.authored_diagnostics import AuthoredDiagnostics
            can = VirtualCan(13, [BusProfile(500_000, 2_000_000, 8)] * 4, {})
            provider_snapshot = AuthoredDiagnostics(runtimes, model, SimpleNamespace(bus=can)).snapshot()
            for node, identity in ((1, first_a), (2, first_b)):
                native = provider_snapshot['nodes'][node]['native_snapshot']
                self.assertIsNotNone(native)
                self.assertEqual((native['node'], native['boot'], native['generation']),
                                 (node, identity[1], 1))
                self.assertEqual({task for task, _ in native['tasks']}, set(runtimes[node].tasks))
            objects = {row['object_id']: row['name'] for row in json.loads(definition.catalog.export())['objects']}
            consumer = next(key for key, name in objects.items() if name == 'Relay.Consumer')
            routes = {identity: definition.catalog.handle(identity).index for identity in objects
                      if definition.catalog.handle(identity).index in set().union(*(node.slots for node in runtimes.values()))}
            authorize = lambda actor, action, resource: actor == 'operator' or action in {'open', 'read', 'subscribe'}
            acquisition = AcquisitionManager((model.nodes[0].boot_id, 1), routes.values(), authorize)
            controls = ReferenceControls(acquisition, routes, None, ())
            controls.service = LocalCalibration(definition.catalog, definition.dataset, runtimes[1],
                                                authorize=lambda *_: False, journal=lambda _: None)
            deployment = ProjectStaging(root / 'staging', authorize)
            loop, endpoint, credentials, _ = owners.enter_context(
                remote_engineering(controls, root, model, deployment, definition.catalog, 1))

            def call(action, *args, **kwargs):
                return loop.run_until_complete(asyncio.to_thread(action, *args, **kwargs))

            operator, _ = call(connect, endpoint, credentials, 'operator')
            with operator:
                staged = call(stage_bundle, operator, bundle['manifest'], declare_sizes=True)
                self.assertEqual(staged['validation_scope'], 'HOST_METADATA_ONLY')
                self.assertEqual(staged['identity'], manifest.identity)
                self.assertFalse(staged['activation_available'])
                with self.assertRaisesRegex(RemoteError, 'execution admission is unavailable'):
                    call(operator.call, 'deploy-activate',
                         manifest=Path(bundle['manifest']).read_text(), expected_generation=0)

            measurement, device = call(connect, endpoint, credentials, 'reader')
            telemetry, _ = call(connect, endpoint, credentials, 'reader')
            owners.enter_context(measurement)
            owners.enter_context(telemetry)
            self.assertEqual(device['boot'].replace('-', ''), model.nodes[0].boot_id)
            call(measurement.call, 'subscribe', object_id=consumer, depth=16)
            call(telemetry.call, 'telemetry-attach', objects=[consumer])
            writer = SegmentWriter(root / 'recording', {slot: objects[identity] for identity, slot in routes.items()})
            owners.callback(lambda: None if writer.closed else writer.close())
            windows, pending = [], []
            releases = {1: [], 2: []}
            for now in range(20 * MS, 281 * MS, 20 * MS):
                if now in (100 * MS, 200 * MS):
                    node = 1 if now == 100 * MS else 2
                    process = runtimes.pop(node).process
                    process.kill()
                    self.assertEqual(process.wait(timeout=5), -SIGKILL)
                    model.schedule_fault(now, node, 'stop')
                    if node == 1:
                        peer.clear_source()
                if now in (140 * MS, 240 * MS):
                    node = 1 if now == 140 * MS else 2
                    model.schedule_fault(now, node, 'reboot')
                    self.assertTrue(writer.submit(Window(tuple(pending), end_ns=now - 1)))
                    windows.append(tuple(pending))
                    pending.clear()
                    model.run_until(now)
                    pids[node].append(start(node, now))
                model.run_until(now)
                controls.tick = now
                if a := runtimes.get(1):
                    a.receive(0, 801, bytes.fromhex('0004000000000000'), 0, now)
                    local = a.advance(now)
                    peer.publish(local, delay_ns=100 * MS if now == 80 * MS else 1)
                    releases[1].extend(local)
                    pending.extend(local)
                if b := runtimes.get(2):
                    peer.update(b)
                    local = b.advance(now)
                    releases[2].extend(local)
                    pending.extend(local)
                    for row in local:
                        acquisition.publish(acquisition.incarnation, row.slot, row.source_ns, row, now_ns=now)
            self.assertTrue(writer.submit(Window(tuple(pending), end_ns=280 * MS)))
            windows.append(tuple(pending))
            self.assertEqual(writer.close()['status'], 'COMPLETE')
            self.assertEqual({row.core for rows in releases.values() for row in rows}, {0, 1, 2, 3})
            self.assertEqual({row.task for rows in releases.values() for row in rows}, {9, 10, 11, 12, 32})
            self.assertTrue(all(row.parameter_revision.hex() == definition.dataset.identity
                                for rows in releases.values() for row in rows))
            for node, incarnations in pids.items():
                self.assertEqual(len(set(incarnations)), 2)
                self.assertEqual({row.boot.hex() for row in releases[node]}, {item[1] for item in incarnations})
            outcomes = {event.get('outcome') for event in model.trace}
            self.assertTrue({'stale_boot', 'peer_hello', 'peer_synchronized'} <= outcomes)

            measured = call(measurement.call, 'measure', object_id=consumer)
            relayed = call(telemetry.call, 'telemetry-poll')['observations'][consumer]
            self.assertEqual(measured, relayed)
            self.assertEqual(measured['dropped'], 0)
            rows = [row for row in releases[2] if row.task == 12]
            self.assertEqual([row['quality'] for row in measured['samples']], [row.quality for row in rows])
            self.assertTrue(any(row.quality & 1 and unpack('<d', row.bits.to_bytes(8, 'little')) == (11.,)
                                for row in rows))
            self.assertFalse(next(row for row in rows if row.dispatch_ns == 100 * MS).quality & 1)
            self.assertTrue(rows[-1].quality & 1)
            self.assertLess(rows[-1].source_ns, rows[-1].dispatch_ns)
            self.assertEqual(next(row for row in rows if row.dispatch_ns == 100 * MS).boot.hex(), first_b[1])
            self.assertTrue(any(row.dispatch_ns == 220 * MS and row.boot.hex() == pids[1][1][1]
                                for row in releases[1]))
            result = []
            for segment in sorted((root / 'recording').glob('*.mf4')):
                mdf = Mdf(str(segment), convert_after_read=False)
                names = ('DispatchNs', 'SourceNs', 'Quality', 'Commit', 'Boot0', 'Boot8',
                         *(f'ParameterRevision{offset}' for offset in range(0, 32, 8)))
                columns = (mdf.get_channel_data(f'Relay.Consumer.{name}') for name in names)
                for stamp, source, quality, commit, lo, hi, *revision in zip(*columns):
                    boot = b''.join(int(lane).to_bytes(8, 'big') for lane in (lo, hi))
                    digest = b''.join(int(lane).to_bytes(8, 'big') for lane in revision)
                    result.append((stamp, source, quality, commit, boot, digest))
            self.assertEqual(result, [(row.dispatch_ns, row.source_ns, row.quality, row.commit,
                                       row.boot, row.parameter_revision) for row in rows])
            if evidence := environ.get('VCLP_AUTHORED_NODE_EVIDENCE'):
                Path(evidence).write_text(json.dumps({
                    'system_boot': device['boot'], 'owners': pids, 'deployment': manifest.identity,
                    'dataset': definition.dataset.identity, 'stage_scope': staged['validation_scope'], 'consumer': [
                        asdict(row) | {'boot': row.boot.hex(), 'parameter_revision': row.parameter_revision.hex()}
                        for row in rows], 'mdf_windows': list(map(len, windows)),
                }, indent=2) + '\n')
