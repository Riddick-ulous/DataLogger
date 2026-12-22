"""Network XCP visibility for native authored tasks under scheduled calibration."""
from contextlib import ExitStack
import json
from os import environ
from pathlib import Path
from shutil import copytree
import socket
from struct import pack, unpack_from
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from uuid import UUID, uuid4

from mdfreader import Mdf

from core.time.status import TimeStatus
from engineering.common.session import EngineeringSession
from engineering.sysadmin.project import build
from engineering.sysadmin.project_process import verify_local_project
from services.mdf.segment_writer import SegmentWriter, Window
from services.standards.calibration_draft import CalibrationDraft
from services.standards.xcplite_readonly import LoopbackReadOnly, generated_a2l
from simulation.virtual_ecu.authored_calibration import AuthoredCalibration
from simulation.virtual_ecu.authored_nodes import open_authored_node, open_authored_peers
from simulation.virtual_ecu.authored_xcp import AuthoredXcpMeasurement
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.reference_sil import authorized
from test_authored_calibration import calibration_fixture

LIBRARY = environ.get('VCLP_SCOPED_XCPLITE')
MS = 1_000_000


@skipUnless(LIBRARY, 'set VCLP_SCOPED_XCPLITE to the qualified scoped shared library')
class AuthoredXcpTest(TestCase):
    def test_scoped_xcp_reads_both_native_owners_across_dataset_activation(self):
        with TemporaryDirectory() as directory, ExitStack() as stack:
            root = Path(directory)
            fixture = root / 'fixture'
            copytree('examples/sn01_distributed', fixture)
            path = calibration_fixture(fixture)
            plan = build(path, plan_only=True, distributed_plan=True)['plan']
            bundle = build(path, placement_plan=plan)
            manifest, project, _ = verify_local_project(bundle['manifest'])
            model = VirtualECU(36)
            model.boot()
            nodes = {index: stack.enter_context(open_authored_node(
                bundle['manifest'], index, model.nodes[index].boot_id, 20 * MS)) for index in (1, 2)}
            peer, = open_authored_peers(model, project, manifest)
            xcp = AuthoredXcpMeasurement(project.catalog, manifest.identity, nodes)
            coordinator = AuthoredCalibration(project.catalog, project.dataset, nodes, authorize=authorized,
                                              journal=lambda _: None)
            names = {row['name']: row['object_id'] for row in json.loads(project.catalog.export())['objects']}
            output = []

            def step(stamp):
                model.run_until(stamp)
                nodes[1].receive(0, 801, bytes.fromhex('0004000000000000'), 0, stamp)
                a = nodes[1].advance(stamp)
                peer.publish(a)
                peer.update(nodes[2])
                b = nodes[2].advance(stamp)
                for batch in (a, b):
                    xcp.publish(batch)
                output.extend((*a, *b))

            for now in range(20 * MS, 81 * MS, 20 * MS):
                step(now)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reserve:
                reserve.bind(('127.0.0.1', 0))
                port = reserve.getsockname()[1]
            endpoint = LoopbackReadOnly(LIBRARY, xcp.mapping, xcp)
            endpoint.start(port)
            stack.callback(endpoint.close)
            client = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            client.settimeout(4)
            client.connect(('127.0.0.1', port))
            sequence = 0

            def command(payload):
                nonlocal sequence
                sequence += 1
                client.send(pack('<HH', len(payload), sequence) + payload)
                reply = client.recv(4096)
                self.assertEqual(len(reply) - 4, unpack_from('<H', reply)[0])
                return reply[4:]

            self.assertEqual(command(b'\xff\x00')[:2], b'\xff\x04')
            upload = command(b'\xfa\x04')
            remaining, = unpack_from('<I', upload, 4)
            a2l = bytearray()
            while remaining:
                amount = min(remaining, 32)
                data = command(bytes((0xf5, amount)))
                self.assertEqual(len(data), amount + 1)
                self.assertEqual(data[0], 0xff)
                a2l.extend(data[1:])
                remaining -= amount
            self.assertEqual(a2l, generated_a2l(xcp.mapping))
            self.assertIn(b'MEASUREMENT App.Output', a2l)
            self.assertIn(b'MEASUREMENT Relay.Consumer', a2l)
            self.assertNotIn(b'MEASUREMENT CAN.Input', a2l)
            addresses = [project.catalog.handle(names[name]).index + 1 for name in ('App.Output', 'Relay.Consumer')]
            def read(address):
                return command(pack('<BBBBI', 0xf4, 8, 0, 0x80, address))

            before = [read(address) for address in addresses]
            self.assertTrue(all(result[0] == 0xff for result in before))
            self.assertEqual(command(pack('<BBBBI', 0xf3, 1, 0, 0x80, addresses[0]) + b'x'), b'\xfe\x24')
            for payload in (b'\xd6', pack('<BBH', 0xd5, 0, 1),
                            pack('<BBHB', 0xd4, 0, 0, 1), pack('<BBHBB', 0xd3, 0, 0, 0, 2),
                            pack('<BBHBB', 0xe2, 0, 0, 0, 0),
                            *(pack('<BBBBI', 0xe1, 0xff, 8, 0x80, address) for address in addresses),
                            pack('<BBHHBB', 0xe0, 0x10, 0, endpoint.event, 1, 0),
                            pack('<BBH', 0xde, 2, 0), b'\xdd\x01'):
                self.assertEqual(command(payload)[0], 0xff)
            stock = project.dataset
            clock = TimeStatus(UUID(int=36), 1, UUID(hex=model.nodes[0].boot_id), 1, 'LOCKED', 100, 80 * MS)

            def draft(actor, count):
                session = EngineeringSession(actor, calibration=coordinator.service, authorize=authorized)
                return session, CalibrationDraft(session, xcp.mapping, 1, project.catalog.sha256,
                                                 stock.identity, expected=count, binding=coordinator.incarnations)

            def parameter(name):
                return project.catalog.handle(names[name]).index + 1

            with self.assertRaises(PermissionError):
                draft('reader', 1)
            session, writer = draft('operator', 7)
            abandoned, partial = draft('operator', 2)
            scalar = parameter('App3.STEP')
            partial.write(scalar, 'scalar', (), pack('<d', 2.))
            with self.assertRaisesRegex(ValueError, 'Incomplete'):
                partial.stage(uuid4(), 80 * MS)
            abandoned.close()
            with self.assertRaises(PermissionError):
                partial.write(scalar, 'scalar', (), pack('<d', 2.))
            rival, stale = draft('operator', 1)
            stale.write(scalar, 'scalar', (), pack('<d', 3.))
            with self.assertRaises(PermissionError):
                writer.write(addresses[0], 'scalar', (), pack('<d', 1.))
            with self.assertRaisesRegex(ValueError, 'complete typed scalar'):
                writer.write(scalar, 'scalar', (), b'\x00')
            with self.assertRaisesRegex(ValueError, 'coordinate'):
                writer.write(parameter('App2.MAP'), 'cell', (0, 3), pack('<d', 9.))
            writer.write(scalar, 'scalar', (), pack('<d', 2.))
            for index, value in enumerate((4., 6.)):
                writer.write(parameter('App.CURVE'), 'cell', (index,), pack('<d', value))
            for row, values in enumerate(((3., 5.), (5., 7.))):
                for column, value in enumerate(values):
                    writer.write(parameter('App2.MAP'), 'cell', (row, column), pack('<d', value))
            identity = uuid4()
            proposed = writer.stage(identity, 80 * MS)
            edit = session._own(identity, 'prepare')
            target = edit.target
            self.assertEqual(target.identity, proposed)
            self.assertEqual(coordinator.revision(), stock.identity)
            coordinator.prepare_transaction(edit, 80 * MS, clock)
            coordinator.arm_transaction(edit, now=80 * MS, stamp=100 * MS, clock=clock,
                                        participant_times={1: clock, 2: clock}, deadline=100 * MS,
                                        min_lead=MS, max_uncertainty=1000, max_sync_age=100 * MS)
            coordinator.activate_transaction(edit, 100 * MS, clock, {1: clock, 2: clock})
            with self.assertRaisesRegex(ValueError, 'Working Calibration is stale'):
                stale.stage(uuid4(), 100 * MS)
            rival.close()
            for now in (100 * MS, 120 * MS, 140 * MS):
                step(now)
            self.assertEqual(coordinator.revision(), target.identity)
            after = [read(address) for address in addresses]
            self.assertTrue(all(result[0] == 0xff for result in after))
            self.assertNotEqual(before, after)
            endpoint.emit_commit()
            dto = client.recv(4096)
            self.assertEqual(dto[-16:], b''.join(result[1:] for result in after))
            self.assertEqual(command(b'\xdd\x00')[0], 0xff)

            writer = SegmentWriter(root / 'mdf', {project.catalog.handle(key).index: name for name, key in names.items()},
                                   catalog=project.catalog, datasets=(stock, target), dataset_group=UUID(int=36))
            try:
                self.assertTrue(writer.submit(Window(tuple(output), end_ns=140 * MS)))
            finally:
                report = writer.close()
            self.assertEqual(report['status'], 'COMPLETE')
            data = Mdf(str(root / 'mdf' / 'segment_000000.mf4'), convert_after_read=False)
            for name, expected in zip(('App.Output', 'Relay.Consumer'), after):
                self.assertEqual(data.get_channel_data(name)[-1:].astype('<f8').tobytes(), expected[1:])
                digest = b''.join(int(data.get_channel_data(f'{name}.ParameterRevision{offset}')[-1]).to_bytes(8, 'big')
                                  for offset in range(0, 32, 8))
                self.assertEqual(digest.hex(), target.identity)
            nodes[2].process.kill()
            nodes[2].process.wait(5)
            xcp.refresh(nodes)
            self.assertEqual(read(addresses[0]), after[0])
            self.assertEqual(read(addresses[1]), b'\xfe\x24')
            if evidence := environ.get('VCLP_AUTHORED_XCP_EVIDENCE'):
                Path(evidence).write_text(json.dumps({'deployment': manifest.identity,
                    'bindings': addresses, 'before': [unpack_from('<d', item, 1)[0] for item in before],
                    'after': [unpack_from('<d', item, 1)[0] for item in after],
                    'dataset': target.identity, 'native_observations': len(output),
                    'write_mode': 'DENIED', 'retired_remote_read': 'DENIED',
                    'local_staged_edit_count': 7, 'incomplete_disconnected_and_stale_drafts_rejected': True},
                    indent=2) + '\n')
