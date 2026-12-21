"""Bidirectional native exchange with independently disrupted typed streams."""
from contextlib import ExitStack
import json
from pathlib import Path
from shutil import copytree
from struct import unpack
from tempfile import TemporaryDirectory
from unittest import TestCase

from engineering.sysadmin.project import build
from engineering.sysadmin.project_process import verify_local_project
from simulation.virtual_ecu.authored_nodes import open_authored_node, open_authored_peers
from simulation.virtual_ecu.model import VirtualECU

MS = 1_000_000


class AuthoredPeerGroupsTest(TestCase):
    def test_typed_independent_rates_and_reverse_application_input(self):
        with TemporaryDirectory() as directory, ExitStack() as owners:
            root = Path(directory)
            fixture = root / 'fixture'
            copytree('examples/sn01_distributed', fixture)
            path = fixture / 'project.json'
            cfg = json.loads(path.read_bytes())
            cfg['applications'][0]['period_ns'] = 40 * MS
            cfg['applications'][0]['inputs'].append('AUX_3')
            cfg['outputs'][0]['kind'] = 'u32'
            path.write_text(json.dumps(cfg))
            producer = fixture / 'producer.c'
            producer.write_text(producer.read_text().replace('    memcpy(&row.bits, &value, sizeof(value));', '''
    if (output == PROJECT_FAST) {
        row.type = 5;
        row.bits = (uint32_t)value;
    } else {
        memcpy(&row.bits, &value, sizeof(value));
    }'''))
            relay = fixture / 'relay.c'
            relay.write_text(relay.read_text().replace('    memcpy(&addition, &fast.bits, sizeof(addition));',
                                                       '    addition = (double)fast.bits;').replace(
                '    double increment;', '''#if PROJECT_TASK_ID == 10
    vclp_value_t reverse = {0};
    if (api->read(ctx, PROJECT_AUX_3, &reverse) == VCLP_OK && reverse.bits != 0) value += 10.;
#endif
    double increment;'''))
            plan = build(path, plan_only=True, distributed_plan=True)['plan']
            bundle = build(path, placement_plan=plan)
            manifest, definition, _ = verify_local_project(bundle['manifest'])
            groups = definition.descriptor['peer_groups']
            self.assertEqual([(group['source'], group['destination'], group['period_ns'],
                               list(group['objects'].values())) for group in groups],
                             [(1, 2, 20 * MS, [5]), (1, 2, 40 * MS, [10]), (2, 1, 40 * MS, [10])])
            model = VirtualECU(45)
            model.boot()
            nodes = {index: owners.enter_context(open_authored_node(
                bundle['manifest'], index, model.nodes[index].boot_id, 20 * MS)) for index in (1, 2)}
            fast, slow, reverse = open_authored_peers(model, definition, manifest)
            observations, independent = {}, []
            for now in range(20 * MS, 221 * MS, 20 * MS):
                model.run_until(now)
                if now == 100 * MS:
                    fast.wire.sequence += 1  # Retire one packet only on the fast stream.
                for index, owner in nodes.items():
                    for peer in (fast, slow, reverse):
                        if peer.destination == index:
                            peer.update(owner)
                    if index == 1:
                        owner.receive(0, 801, bytes.fromhex('0004000000000000'), 0, now)
                    for row in (rows := owner.advance(now)):
                        observations[(now, row.task)] = row
                    for peer in (fast, slow, reverse):
                        if peer.source == index:
                            peer.publish(rows)
                if now == 100 * MS:
                    model.run_until(now + 1)
                    self.assertIsNone(fast.receiver.current)
                    self.assertIsNotNone(slow.receiver.current)
                    self.assertIsNotNone(reverse.receiver.current)
                    independent.append(now)
            self.assertEqual(independent, [100 * MS])
            self.assertIsNotNone(fast.receiver.current)
            self.assertEqual(fast.receiver.current[1][0][2], 5)
            self.assertEqual(reverse.receiver.current[0].source, 3)
            self.assertEqual(unpack('<d', observations[180 * MS, 10].bits.to_bytes(8, 'little')), (14.,))
            self.assertTrue(observations[220 * MS, 12].quality & 1)
