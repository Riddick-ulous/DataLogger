"""Portable four-core authored graph with actual native local-profile execution."""
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
from struct import unpack
from tempfile import TemporaryDirectory
from unittest import TestCase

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
