"""Distributed scalar/curve/map activation through the native authored banks."""
from contextlib import ExitStack
from dataclasses import replace
import json
from os import environ
from pathlib import Path
from shutil import copytree
from signal import SIGKILL
from struct import unpack
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID, uuid4

from mdfreader import Mdf

from core.datasets.revision import Dataset
from core.time.status import TimeStatus
from engineering.sysadmin.project import build
from engineering.sysadmin.project_process import verify_local_project
from services.calibration.journal import FileJournal
from services.mdf.segment_writer import SegmentWriter, Window
from simulation.virtual_ecu.authored_calibration import AuthoredCalibration
from simulation.virtual_ecu.authored_nodes import AuthoredPeer, open_authored_node
from simulation.virtual_ecu.model import VirtualECU

MS = 1_000_000


def calibration_fixture(fixture):
    path = fixture / 'project.json'
    cfg = json.loads(path.read_bytes())
    cfg['active_cell'] = True
    cfg['parameters'] = [{'token': 'CURVE', 'kind': 'curve',
                          'initial': {'x': [0, 1], 'values': [2, 4]}}]
    cfg['applications'][1]['parameters'].append(
        {'token': 'MAP', 'kind': 'map', 'initial': {'x': [0, 1], 'y': [0, 1], 'values': [[1, 3], [3, 5]]}})
    path.write_text(json.dumps(cfg))
    source = fixture / 'producer.c'
    source.write_text(source.read_text().replace('    value += add;', '''    double curve;
    if (api->param_lookup(ctx, PROJECT_CURVE, .5, 0, PROJECT_LOOKUP_INSTANCE, &curve) != VCLP_OK)
        return VCLP_FAULT;
    value += add + curve;'''))
    source = fixture / 'relay.c'
    source.write_text(source.read_text().replace('    value += addition;', '''    double map;
    if (api->param_lookup(ctx, PROJECT_MAP, .5, .5, PROJECT_LOOKUP_INSTANCE, &map) != VCLP_OK)
        return VCLP_FAULT;
    value += addition + map;'''))
    return path


class AuthoredCalibrationTest(TestCase):
    def test_scheduled_banks_verify_and_fence_uncertain_activation(self):
        with TemporaryDirectory() as directory, ExitStack() as owners:
            root = Path(directory)
            fixture = root / 'fixture'
            copytree('examples/sn01_distributed', fixture)
            path = calibration_fixture(fixture)
            plan = build(path, plan_only=True, distributed_plan=True)['plan']
            bundle = build(path, placement_plan=plan)
            manifest, definition, _ = verify_local_project(bundle['manifest'])
            model = VirtualECU(14)
            model.boot()
            nodes = {index: owners.enter_context(open_authored_node(
                bundle['manifest'], index, model.nodes[index].boot_id, 20 * MS)) for index in (1, 2)}
            peer = AuthoredPeer(model, 1, 2, definition.catalog, manifest.identity, definition.descriptor['placement'])
            coordinator = AuthoredCalibration(definition.catalog, definition.dataset, nodes,
                                              authorize=lambda actor, *_: actor == 'operator',
                                              journal=FileJournal(root / 'audit.jsonl'))
            transaction = coordinator.service
            names = {row['object_id']: row['name'] for row in json.loads(definition.catalog.export())['objects']}
            clocks = TimeStatus(UUID(int=14), 1, UUID(hex=model.nodes[0].boot_id), 1, 'LOCKED', 100, 0)
            output, lookups = [], []

            def step(stamp):
                model.run_until(stamp)
                nodes[1].receive(0, 801, bytes.fromhex('0004000000000000'), 0, stamp)
                a = nodes[1].advance(stamp)
                peer.publish(a)
                peer.update(nodes[2])
                b = nodes[2].advance(stamp)
                for owner, rows in zip(nodes.values(), (a, b)):
                    drops, traces = owner.lookups(rows)
                    self.assertEqual(drops, 0)
                    lookups.extend((stamp, token, ordinal, 0, row.release, payload)
                                   for row, token, ordinal, payload in traces)
                output.extend((*a, *b))

            def ready(tx, now, stamp):
                coordinator.prepare_transaction(tx, now, clocks)
                with self.assertRaisesRegex(ValueError, 'time quality'):
                    coordinator.arm_transaction(tx, now=now, stamp=stamp, clock=clocks,
                                                 participant_times={1: clocks, 2: replace(clocks, uncertainty_ns=5000)},
                                                 deadline=stamp, min_lead=MS, max_uncertainty=1000, max_sync_age=200 * MS)
                coordinator.arm_transaction(tx, now=now, stamp=stamp, clock=clocks,
                                             participant_times={1: clocks, 2: clocks}, deadline=stamp,
                                             min_lead=MS, max_uncertainty=1000, max_sync_age=200 * MS)

            step(20 * MS)
            stock = definition.dataset
            values = json.loads(stock.serialized)['parameters']
            object_for = {name: key for key, name in names.items()}
            values[object_for['App.CURVE']]['values'] = [4, 6]
            values[object_for['App2.MAP']]['values'] = [[3, 5], [5, 7]]
            values[object_for['App3.STEP']] = 2.
            tuned = Dataset.create(definition.catalog, values)
            edit = transaction.stage(uuid4(), 'operator', stock.identity, tuned, 20 * MS)
            ready(edit, 20 * MS, 60 * MS)
            step(40 * MS)
            real_b = nodes[2]._calibrate

            def lose_ack(command):
                real_b(command)
                if command.startswith('cal-apply'):
                    raise RuntimeError('lost calibration acknowledgement')

            with patch.object(nodes[2], '_calibrate', lose_ack):
                with self.assertRaisesRegex(RuntimeError, 'lost calibration acknowledgement'):
                    coordinator.activate_transaction(edit, 60 * MS, clocks, {1: clocks, 2: clocks})
            self.assertEqual(transaction.transactions[edit.identity][1], 'IN_DOUBT')
            for owner in nodes.values():
                with self.assertRaisesRegex(RuntimeError, 'advance rejected'):
                    owner.advance(60 * MS)
            coordinator.reconcile(edit, 60 * MS)
            self.assertEqual(transaction.active.identity, tuned.identity)
            step(60 * MS)
            step(80 * MS)
            rollback = transaction.stage_rollback(uuid4(), 'operator', stock.identity, 80 * MS)
            ready(rollback, 80 * MS, 100 * MS)
            # Loss of clock after arm fences both participants. Fresh readback
            # confirms neither side applied and allows a safe abort.
            with self.assertRaisesRegex(RuntimeError, 'clock admission'):
                coordinator.activate_transaction(
                    rollback, 100 * MS, clocks, {1: clocks, 2: replace(clocks, quality='PARTITIONED')})
            self.assertEqual(transaction.transactions[rollback.identity][1], 'IN_DOUBT')
            with self.assertRaisesRegex(RuntimeError, 'advance rejected'):
                nodes[1].advance(100 * MS)
            coordinator.reconcile(rollback, 100 * MS)
            self.assertEqual(transaction.transactions[rollback.identity][1], 'ABORTED')
            step(100 * MS)

            consumers = [row for row in output if row.task == 12 and row.dispatch_ns > 20 * MS]
            self.assertEqual([unpack('<d', row.bits.to_bytes(8, 'little'))[0] for row in consumers], [26., 32.])
            self.assertTrue(all(row.parameter_revision.hex() == tuned.identity for row in consumers))

            restore = transaction.stage_rollback(uuid4(), 'operator', stock.identity, 100 * MS)
            ready(restore, 100 * MS, 140 * MS)
            step(120 * MS)
            coordinator.activate_transaction(restore, 140 * MS, clocks, {1: clocks, 2: clocks})
            self.assertEqual(transaction.active.identity, stock.identity)
            step(140 * MS)
            step(160 * MS)
            step(180 * MS)
            restored = next(row for row in output if row.task == 12 and row.dispatch_ns == 180 * MS)
            self.assertEqual(unpack('<d', restored.bits.to_bytes(8, 'little')), (23.,))
            self.assertEqual(restored.parameter_revision.hex(), stock.identity)

            # A later edit physically changes only RT-A. Even a fresh RT-B
            # boot cannot turn an uncertain transaction into an applied one.
            partial = transaction.stage(uuid4(), 'operator', stock.identity, tuned, 180 * MS)
            ready(partial, 180 * MS, 220 * MS)
            step(200 * MS)

            def lose_rt_b(command):
                if command.startswith('cal-apply'):
                    raise RuntimeError('RT-B activation unavailable')
                real_b(command)

            with patch.object(nodes[2], '_calibrate', lose_rt_b):
                with self.assertRaisesRegex(RuntimeError, 'RT-B activation unavailable'):
                    fresh = replace(clocks, last_sync_ns=220 * MS)
                    coordinator.activate_transaction(partial, 220 * MS, fresh, {1: fresh, 2: fresh})
            self.assertEqual(transaction.transactions[partial.identity][1], 'IN_DOUBT')
            with self.assertRaisesRegex(RuntimeError, 'disagree'):
                coordinator.reconcile(partial, 220 * MS)
            for owner in nodes.values():
                with self.assertRaisesRegex(RuntimeError, 'advance rejected'):
                    owner.advance(220 * MS)
            before_restart = {node: owner.revision() for node, owner in nodes.items()}
            self.assertEqual(before_restart, {1: tuned.identity, 2: stock.identity})
            nodes[2].process.kill()
            self.assertEqual(nodes[2].process.wait(timeout=5), -SIGKILL)
            nodes[2] = owners.enter_context(open_authored_node(bundle['manifest'], 2, uuid4().hex, 220 * MS))
            with self.assertRaisesRegex(RuntimeError, 'incarnation changed'):
                coordinator.reconcile(partial, 220 * MS)

            # Restart a participant after prepare and before arm on a fresh pair.
            nodes[1] = owners.enter_context(open_authored_node(bundle['manifest'], 1, uuid4().hex, 220 * MS))
            nodes[1].receive(0, 801, bytes.fromhex('0004000000000000'), 0, 220 * MS)
            for node in nodes.values():
                node.advance(220 * MS)
            fresh_clock = replace(clocks, last_sync_ns=220 * MS)
            fresh_coordinator = AuthoredCalibration(definition.catalog, stock, nodes,
                                                    authorize=lambda actor, *_: actor == 'operator',
                                                    journal=FileJournal(root / 'pre-arm.jsonl'))
            pre_arm = fresh_coordinator.service.stage(uuid4(), 'operator', stock.identity, tuned, 220 * MS)
            fresh_coordinator.prepare_transaction(pre_arm, 220 * MS, fresh_clock)
            nodes[2].process.kill()
            self.assertEqual(nodes[2].process.wait(timeout=5), -SIGKILL)
            nodes[2] = owners.enter_context(open_authored_node(bundle['manifest'], 2, uuid4().hex, 240 * MS))
            with self.assertRaisesRegex(RuntimeError, 'incarnation changed'):
                fresh_coordinator.arm_transaction(pre_arm, now=220 * MS, stamp=260 * MS, clock=fresh_clock,
                                                  participant_times={1: fresh_clock, 2: fresh_clock},
                                                  deadline=260 * MS, min_lead=MS, max_uncertainty=1000,
                                                  max_sync_age=200 * MS)
            self.assertEqual([node.revision() for node in nodes.values()], [stock.identity] * 2)
            self.assertEqual(fresh_coordinator.service.transactions[pre_arm.identity][1], 'PREPARED')

            writer = SegmentWriter(root / 'mdf', {row.slot: str(row.slot) for row in output},
                                   catalog=definition.catalog, datasets=(stock, tuned), dataset_group=UUID(int=14))
            try:
                self.assertTrue(writer.submit(Window(tuple(output), end_ns=200 * MS, lookups=tuple(lookups))))
            finally:
                report = writer.close()
            self.assertEqual(report['status'], 'COMPLETE', report)
            mdf = Mdf(str(root / 'mdf' / 'segment_000000.mf4'), convert_after_read=False)
            raw = mdf.get_channel_data('Calibration.Lookup.RecordV1')
            reconstructed = {bytes(row)[:32].hex() for row in raw}
            self.assertEqual(reconstructed, {stock.identity, tuned.identity})
            for dataset in (stock, tuned):
                artifact = root / 'mdf' / f'dataset-{dataset.identity}.json'
                self.assertEqual(Dataset.load(definition.catalog, artifact.read_bytes(), dataset.identity), dataset)
            lookups_by_revision = {(bytes(row)[:32].hex(), unpack('<5d', bytes(row)[32:72])[-1]) for row in raw}
            self.assertTrue({(stock.identity, 3.), (tuned.identity, 5.)} <= lookups_by_revision)
            count = 0
            for slot in {row.slot for row in output}:
                rows = [row for row in output if row.slot == slot]
                columns = ('DispatchNs', 'SourceNs', 'Quality', 'Commit', 'Boot0', 'Boot8',
                           *(f'ParameterRevision{offset}' for offset in range(0, 32, 8)))
                samples = mdf.get_channel_data(str(slot)).view('<u8')
                self.assertEqual(list(map(int, samples)), [row.bits for row in rows])
                fields = [mdf.get_channel_data(f'{slot}.{column}') for column in columns]
                actual = []
                for dispatch, source, quality, commit, lo, hi, *revision in zip(*fields):
                    boot = b''.join(int(lane).to_bytes(8, 'big') for lane in (lo, hi))
                    digest = b''.join(int(lane).to_bytes(8, 'big') for lane in revision)
                    actual.append((dispatch, source, quality, commit, boot, digest))
                self.assertEqual(actual, [(row.dispatch_ns, row.source_ns, row.quality, row.commit,
                                           row.boot, row.parameter_revision) for row in rows])
                count += len(actual)
            if evidence := environ.get('VCLP_AUTHORED_CAL_EVIDENCE'):
                Path(evidence).write_text(json.dumps({
                    'stock': stock.identity, 'tuned': tuned.identity, 'apply_ns': 60 * MS,
                    'measurements': count, 'lookup_rows': len(raw), 'confirmed_partition_abort': True,
                    'pre_arm_reboot_rejected': True,
                    'partial_status': transaction.transactions[partial.identity][1],
                    'native_revisions_before_restart': before_restart, 'previous_good_restored_ns': 140 * MS,
                }, indent=2) + '\n')
