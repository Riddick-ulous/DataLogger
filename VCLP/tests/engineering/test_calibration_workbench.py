from contextlib import ExitStack, suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
import unittest
from uuid import UUID, uuid4

from engineering.common.calibration_client import apply
from engineering.network.client import Client, RemoteError
from engineering.sysinspect.session_recording import SessionRecording
import test_network


@unittest.skipUnless((Path('build/host') / 'vclp_virtual_runtime').is_file(), 'native host required')
class CalibrationWorkbenchTest(unittest.TestCase):
    def test_owner_loss_before_and_after_rebased_native_activation(self):
        import json
        from hashlib import sha256

        from core.catalog.catalog import canonical_bytes
        from engineering.cli.__main__ import open_host
        from engineering.common.session import EngineeringSession
        from services.calibration.patch import revision_sets
        from services.calibration.recovery import recover_requests

        for arm in (False, True):
            with self.subTest(arm=arm), TemporaryDirectory() as folder:
                journal_path = Path(folder) / 'journal'
                tx = uuid4()
                with suppress(BrokenPipeError), open_host(Path('build/host'), journal_path, uuid4().hex,
                                                         'operator', editable=True) as host:
                    catalog = host.service.catalog
                    ids = {row['name']: row['object_id'] for row in host.call('catalog', {})}
                    baseline = host.service.active
                    right = EngineeringSession('operator', calibration=host.service, authorize=host.authorize)
                    edits = [{'object': ids['curve'], 'plane': 'cell', 'coordinates': [1],
                              'operation': 'set', 'value': 9.0}]
                    writes, dependencies = revision_sets(catalog, baseline, [ids['curve']])
                    expected = {'objects': writes, 'dependencies': dependencies}
                    staged = right.stage_patch(tx, baseline.identity, edits, 0, expected=expected)
                    left = uuid4()
                    host.engineering.stage_scalar(left, baseline.identity, ids['Parameter.Gain'], 4.0, 0)
                    host.engineering.prepare(left, 1)
                    host.engineering.activate_at_boundary(left, 1)
                    native_before = host.bank.revision()
                    right.prepare(tx, 2)
                    target = right.stage_patch(tx, baseline.identity, edits, 2, expected=expected)
                    self.assertNotEqual(target, staged)
                    self.assertEqual(host.bank.revision(), native_before)

                    def lose_owner():
                        host.bank.process.kill()
                        host.bank.process.wait(timeout=5)

                    if arm:
                        journal = host.journal

                        def interrupted(entry):
                            if entry.phase == 'VERIFY':
                                self.assertEqual(host.bank.revision(), target)
                                lose_owner()
                                raise OSError('Owner lost before verified commit')
                            journal(entry)

                        host.journal = interrupted
                        with self.assertRaisesRegex(OSError, 'Owner lost'):
                            right.activate_at_boundary(tx, 3)
                    else:
                        lose_owner()

                status = 'IN_DOUBT' if arm else 'PREPARED'
                self.assertEqual(recover_requests(journal_path)[tx], ('operator', target, status))
                rebase, = [row for line in journal_path.read_text().splitlines() if
                           (row := json.loads(line))['transaction'] == str(tx) and
                           row['phase'] == 'PREPARE' and row['outcome'] == 'STARTED']
                self.assertEqual(rebase['requested_base'], baseline.identity)
                self.assertEqual(rebase['request_sha256'],
                                 sha256(canonical_bytes([baseline.identity, edits, expected])).hexdigest())
                with open_host(Path('build/host'), journal_path, uuid4().hex, 'operator', editable=True) as fresh:
                    self.assertEqual(fresh.bank.revision(), baseline.identity)
                    self.assertEqual(fresh.service.fault, arm)
                    self.assertEqual(fresh.service.recovered_outcome(tx, 'operator'), status)
                    with self.assertRaises(PermissionError):
                        fresh.engineering.reconcile(tx, 4)

    def test_patch_named_datasets_conflict_restore_and_recorded_history(self):
        with TemporaryDirectory() as folder, ExitStack() as stack:
            root = Path(folder)
            host = test_network.NetworkEngineering()
            stack.callback(host.doCleanups)
            _, device = host.start(root)
            a, b, reader = (stack.enter_context(Client(device['endpoint'])) for _ in range(3))
            for client, role in ((a, 'operator'), (b, 'operator'), (reader, 'reader')):
                client.hello(device, test_network.KEYS[role])
            objects = {row['name']: row['object_id'] for row in a.call('catalog', parameters_only=True)}
            map_id, curve_id = objects['map'], objects['curve']

            def edit(identity, plane, indices, value, operation='set'):
                return dict(object=identity, plane=plane, coordinates=indices, operation=operation, value=value)

            original = a.call('calibration-view', object=map_id)
            base = original['revision']
            a.call('dataset-freeze', base=base, name='initial')
            a.call('record-start', name='calibration')
            patch = [edit(map_id, 'cell', [1, 1], 8), edit(map_id, 'cell', [0, 0], 1, 'add')]
            self.assertEqual(apply(a, 'calibration-patch', base=base, edits=patch)['state'], 'CONFIRMED')
            left = a.call('calibration-view', object=map_id)
            self.assertEqual(left['value']['values'][1][1], 8)
            a.call('dataset-freeze', base=left['revision'], name='map-edits')
            with self.assertRaisesRegex(RemoteError, 'stale calibration base'):
                b.call('calibration-patch', tx=str(uuid4()), base=base, edits=[edit(curve_id, 'cell', [1], 5)])
            with self.assertRaises(RemoteError) as denied:
                reader.call('dataset-freeze', base=left['revision'], name='denied')
            self.assertEqual(denied.exception.code, 'ACCESS_DENIED')
            sleep(.12)
            evidence = reader.call('calibration-view', object=map_id)
            self.assertTrue(any(obs['revision'] == left['revision'] and obs['boot'] == device['boot'].replace('-', '')
                                for obs in evidence['lookups']))
            self.assertEqual(apply(a, 'dataset-restore', base=left['revision'], target='initial')['state'], 'CONFIRMED')
            curve = b.call('calibration-view', object=curve_id)
            edits = [edit(curve_id, 'cell', [1], 5), edit(curve_id, 'x', [1], curve['value']['x'][1] + 1)]
            right = apply(b, 'calibration-patch', base=base, edits=edits)
            self.assertEqual(right['state'], 'CONFIRMED')
            sleep(.25)
            preview = b.call('dataset-merge', base=right['target'], ancestor='initial', target='map-edits')
            self.assertEqual(preview['conflicts'], [])
            merged = apply(b, 'dataset-merge', base=right['target'], ancestor='initial', target='map-edits')
            self.assertEqual(merged['state'], 'CONFIRMED')
            sleep(.25)
            second_map = apply(a, 'calibration-patch', base=merged['target'], edits=[edit(map_id, 'cell', [1, 1], 9)])
            self.assertEqual(second_map['state'], 'CONFIRMED', (second_map, a.call('status'), a.call('record-status')))
            sleep(.25)
            conflict = a.call('dataset-merge', base=second_map['target'], ancestor='initial', target='map-edits')
            self.assertEqual(conflict['conflicts'], [map_id])
            self.assertIn(map_id, a.call('dataset-compare', base=second_map['target'], target='initial')['changes'])
            with self.assertRaisesRegex(RemoteError, 'strictly increasing'):
                apply(a, 'calibration-patch', base=second_map['target'], edits=[edit(curve_id, 'x', [1], -10)])
            self.assertEqual(apply(a, 'dataset-restore', base=second_map['target'], target='initial')['state'], 'CONFIRMED')
            self.assertEqual(a.call('record-stop')['status'], 'COMPLETE')
            history = list(SessionRecording(root / 'recordings/calibration').dataset_revisions())
            self.assertTrue({left['revision'], merged['target'], base} <= {record[-2] for record in history})

    def test_revision_sets_idempotence_and_session_fencing(self):
        with TemporaryDirectory() as folder, ExitStack() as stack:
            host = test_network.NetworkEngineering()
            stack.callback(host.doCleanups)
            _, device = host.start(Path(folder))
            a, b = [stack.enter_context(Client(device['endpoint'])) for _ in range(2)]
            for client in (a, b):
                client.hello(device, test_network.KEYS['operator'])
            keys = {row['name']: row['object_id'] for row in a.call('catalog', parameters_only=True)}
            scalar, curve = keys['Parameter.Gain'], keys['curve']
            for client in (a, b):
                self.assertIn('active_revision', client.call('status'))
            left = a.call('calibration-revisions', objects=[scalar])
            right = b.call('calibration-revisions', objects=[curve])
            self.assertEqual(left['base'], right['base'])

            def patch(obj, plane, coordinate, value, evidence):
                return dict(evidence, tx=str(uuid4()), edits=[dict(
                    object=obj, plane=plane, coordinates=coordinate, operation='set', value=value)])

            x = patch(scalar, 'scalar', [], 3.0, left)
            y = patch(curve, 'cell', [1], 6.0, right)
            target = a.call('calibration-patch', **x)
            y_staged = b.call('calibration-patch', **y)
            conflicting = patch(scalar, 'scalar', [], 4.0, left)
            b.call('calibration-patch', **conflicting)
            with self.assertRaises(RemoteError):
                b.call('calibration-patch', **x)
            with self.assertRaises(RemoteError):
                a.call('calibration-patch', **(x | {'base': '0' * 64}))
            for phase in ('prepare', 'activate', 'activate'):
                a.call(phase, tx=x['tx'])
            self.assertEqual(a.call('calibration-patch', **x), target)
            with self.assertRaisesRegex(RemoteError, 'Calibration conflict'):
                b.call('prepare', tx=conflicting['tx'])
            self.assertEqual(b.call('status')['active_revision'], target)
            with self.assertRaisesRegex(RemoteError, 'Calibration conflict'):
                b.call('calibration-patch', **patch(scalar, 'scalar', [], 4.0, left))
            with self.assertRaises(RemoteError) as stale:
                b.call('calibration-patch', **(y | {'context': y['context'] | {'boot': str(uuid4())}}))
            self.assertEqual(stale.exception.code, 'STALE_GENERATION')
            for phase in ('prepare', 'activate'):
                b.call(phase, tx=y['tx'])
            y_target = b.call('calibration-patch', **y)
            self.assertNotEqual(y_target, y_staged)
            self.assertEqual(b.call('status')['active_revision'], y_target)
            self.assertEqual(b.call('parameter', object=scalar), 3.0)
            self.assertEqual(b.call('parameter', object=curve)['values'][1], 6.0)
            from services.calibration.recovery import recover_requests

            recovered = recover_requests(Path(folder) / 'calibration.journal')
            self.assertEqual(recovered[UUID(y['tx'])], ('operator', y_target, 'APPLIED'))

    def test_recording_backpressure_rejects_before_native_activation(self):
        from threading import Event
        from engineering.cli.__main__ import open_host

        with TemporaryDirectory() as folder, ExitStack() as stack:
            root = Path(folder)
            host = stack.enter_context(open_host(Path('build/host'), root / 'journal', uuid4().hex,
                                                 'operator', editable=True))
            # The worker is stopped after one dequeued write. The ordinary
            # bounded host queue can then be driven to exhaustion deterministically.
            entered, release = Event(), Event()
            stack.callback(release.set)
            host.call('record-start', {'path': str(root / 'burst')})

            def stall(_):
                entered.set()
                if not release.wait(5):
                    raise RuntimeError('Test did not release Capture writer')

            host.writer.stage_hook = stall
            ids = {row['name']: row['object_id'] for row in host.call('catalog', {})}
            committed = []
            rejected = None
            for index in range(20):
                base = host.service.active.identity
                tx = str(uuid4())
                args = dict(tx=tx, object=ids['map'] if index % 2 else ids['Parameter.Gain'],
                            base=base, value=10 + index)
                if index % 2:
                    args['coordinates'] = [1, 1]
                host.call('cell' if index % 2 else 'scalar', args)
                host.call('prepare', {'tx': tx})
                try:
                    host.call('activate', {'tx': tx})
                except ValueError as error:
                    self.assertIn('reservation exhausted', str(error))
                    self.assertEqual(host.bank.revision(), base)
                    self.assertEqual(host.call('outcome', {'tx': tx}), 'PREPARED')
                    self.assertFalse(host.service.fault)
                    host.call('abort', {'tx': tx})
                    rejected = tx
                    break
                committed.append(host.service.active.identity)
                if index == 0:
                    self.assertTrue(entered.wait(5))
            self.assertIsNotNone(rejected)
            self.assertGreaterEqual(len(committed), 2)
            release.set()
            self.assertEqual(host.call('record-stop', {})['status'], 'COMPLETE')
            from core.datasets.revision import checkpoints_from_events
            recording = SessionRecording(root / 'burst')
            checkpoints = checkpoints_from_events(payload for _, name, payload in recording.event_records()
                                                  if name == 'System.Event.RecordV1')
            self.assertEqual([revision for _, revision in checkpoints][1:], committed)

    def test_uncertain_activation_reconciles_using_native_readback(self):
        from engineering.cli.__main__ import open_host

        with TemporaryDirectory() as folder, open_host(
            Path('build/host'), Path(folder) / 'journal', uuid4().hex, 'operator', editable=True
        ) as host:
            tx = str(uuid4())
            base = host.service.active.identity
            scalar = next(row['object_id'] for row in host.call('catalog', {}) if row['name'] == 'Parameter.Gain')
            host.call('scalar', dict(tx=tx, base=base, object=scalar, value=4.0))
            host.call('prepare', {'tx': tx})
            journal = host.journal

            def fail_verification(entry):
                if entry.phase == 'VERIFY':
                    raise OSError('injected journal verification failure')
                journal(entry)

            # Keep durable preflight installed while injecting just one append boundary failure.
            fail_verification.admit_activation = journal.admit_activation
            host.journal = fail_verification
            with self.assertRaisesRegex(OSError, 'injected'):
                host.call('activate', {'tx': tx})
            host.journal = journal
            self.assertEqual(host.call('outcome', {'tx': tx}), 'IN_DOUBT')
            actual = host.bank.revision()
            self.assertNotEqual(base, actual)
            self.assertEqual(host.call('calibration-reconcile', {'tx': tx}), 'APPLIED')
            self.assertEqual(host.service.active.identity, actual)
            self.assertEqual(host.call('parameter', {'object': scalar}), 4.0)
            self.assertEqual(host.call('activate', {'tx': tx}), 'APPLIED')
            self.assertEqual(journal.recovered_requests()[UUID(tx)][-1], 'APPLIED')
