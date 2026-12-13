from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
import unittest
from uuid import uuid4

from engineering.common.calibration_client import apply
from engineering.network.client import Client, RemoteError
from engineering.sysinspect.session_recording import SessionRecording
import test_network


@unittest.skipUnless((Path('build/host') / 'vclp_virtual_runtime').is_file(), 'native host required')
class CalibrationWorkbenchTest(unittest.TestCase):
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
