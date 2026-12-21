"""Existing deployment transaction semantics with two trusted authored revisions."""
from contextlib import ExitStack
from hashlib import sha256
import json
from os import environ
from pathlib import Path
from shutil import copytree
from struct import unpack
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from engineering.common.native_deployment import EngineeringDeployment
from engineering.sysadmin.project import build
from engineering.sysadmin.project_process import verify_local_project
from simulation.virtual_ecu.authored_deployment import AuthoredDeployment
from simulation.virtual_ecu.authored_nodes import AuthoredPeer, open_authored_node
from simulation.virtual_ecu.model import VirtualECU

MS = 1_000_000


def probe(participants, project, manifest):
    model = VirtualECU(13)
    model.boot()
    for node, participant in participants.items():
        model.nodes[node].boot_id = participant.boot
    peer = AuthoredPeer(model, 1, 2, project.catalog, manifest.identity, project.descriptor['placement'])
    for now in range(20 * MS, 61 * MS, 20 * MS):
        model.run_until(now)
        participants[1].receive(0, 801, bytes.fromhex('0004000000000000'), 0, now)
        local = participants[1].advance(now)
        peer.publish(local)
        peer.update(participants[2])
        remote = participants[2].advance(now)
    return local + remote


class AuthoredDeploymentTest(TestCase):
    def test_trusted_rollback_and_uncertain_split_activation(self):
        with TemporaryDirectory() as directory, ExitStack() as owners:
            root = Path(directory)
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
