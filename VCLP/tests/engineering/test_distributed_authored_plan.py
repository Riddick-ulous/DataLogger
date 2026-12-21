"""Portable four-core authored graph with actual native local-profile execution."""
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
from struct import unpack
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4

from mdfreader import Mdf

from engineering.network.project_host import open_project_device
from engineering.sysadmin.project import build


class DistributedAuthoredPlanTest(TestCase):
    def test_four_core_plan_identifies_peer_edges_and_runs_native_fixture(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture = root / 'fixture'
            copytree('examples/sn01_distributed', fixture)
            project = fixture / 'project.json'
            plan = Path(build(project, plan_only=True, distributed_plan=True)['plan'])
            manifest = json.loads(plan.read_bytes())
            graph_path = plan.with_name('placement.json')
            self.assertEqual(sha256(graph_path.read_bytes()).hexdigest(), manifest['sha256']['placement.json'])
            graph = json.loads(graph_path.read_bytes())
            self.assertEqual(graph['catalog_sha256'], manifest['sha256']['catalog.json'])
            self.assertEqual([(task['task'], task['core'], task['node']) for task in graph['participants']],
                             [(9, 0, 1), (10, 1, 1), (11, 2, 2), (12, 3, 2), (32, 0, 1)])
            self.assertEqual({(edge['source_task'], edge['destination_task'], edge['type'])
                              for edge in graph['peer_edges']}, {(10, 11, 10), (32, 11, 10)})
            catalog = json.loads(plan.with_name('catalog.json').read_bytes())
            names = {row['object_id']: row['name'] for row in catalog['objects']}
            self.assertEqual({names[edge['object_id']] for edge in graph['peer_edges']},
                             {'Relay.Local', 'Source.Fast'})
            bundle = build(project)
            with open_project_device(bundle['manifest'], root / 'cal', lambda *_: True,
                                     bytes.fromhex('0004000000000000')) as host:
                self.assertEqual(host.tick, 20_000_000)
                observed = {row.task: (unpack('<d', row.bits.to_bytes(8, 'little'))[0], row.quality & 1)
                            for row in host.last_samples if row.task in (9, 10, 11, 12, 32)}
                self.assertEqual(observed, {9: (3., 1), 10: (4., 1), 11: (10., 1), 12: (11., 1), 32: (5., 1)})
                dataset = host.service.active.identity
                host.call('record-start', {'path': str(root / 'recording')})
                host.call('frame', {})
                tx = str(uuid4())
                parameter, = [identity for identity, name in names.items() if name == 'App3.STEP']
                host.call('scalar', {'tx': tx, 'base': dataset, 'object': parameter, 'value': 2.})
                self.assertEqual(host.call('prepare', {'tx': tx}), 'PREPARED')
                self.assertEqual(host.call('activate', {'tx': tx}), 'APPLIED')
                tuned = host.service.active.identity
                self.assertNotEqual(tuned, dataset)
                for _ in range(4):
                    host.call('frame', {})
                self.assertEqual(host.stop_recording()['status'], 'COMPLETE')

            expected = {'App.Output': 3., 'Relay.Local': 4., 'Relay.Remote': 10.,
                        'Relay.Consumer': 11., 'Source.Fast': 5.}
            captured, consumer_revisions = set(), set()
            for segment in sorted((root / 'recording').glob('*.mf4')):
                mdf = Mdf(str(segment), convert_after_read=False)
                for name, value in expected.items():
                    if name not in mdf:
                        continue
                    self.assertTrue(all(quality & 1 for quality in mdf.get_channel_data(f'{name}.Quality')))
                    words = (mdf.get_channel_data(f'{name}.ParameterRevision{offset}')
                             for offset in range(0, 32, 8))
                    for observed, *identifiers in zip(mdf.get_channel_data(name), *words):
                        revision = b''.join(int(word).to_bytes(8, 'big') for word in identifiers).hex()
                        self.assertIn(revision, (dataset, tuned))
                        if name == 'Relay.Consumer':
                            consumer_revisions.add(revision)
                            self.assertEqual(observed, 12. if revision == tuned else 11.)
                        else:
                            self.assertEqual(observed, value)
                    captured.add(name)
            self.assertEqual(captured, expected.keys())
            self.assertEqual(consumer_revisions, {dataset, tuned})
