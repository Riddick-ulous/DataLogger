"""Reproduce the checked-in SN01 Host project and its passive integration workflow."""
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from mdfreader import Mdf

from core.datasets.revision import checkpoints_from_events
from engineering.common.deployment_review import read_manifest, stage_bundle
from engineering.network.client import Client, RemoteError
from engineering.sysadmin import project as builder
from engineering.sysinspect.download import download
from engineering.ui.workspace import load_workspace
from services.session.library import open_session
import test_local_project_device


class ReferenceProjectTest(TestCase):
    def wait_for(self, reader, predicate):
        deadline = monotonic() + 5
        while monotonic() < deadline:
            value = reader()
            if predicate(value):
                return value
            sleep(.01)
        self.fail(f'Reference project observation did not arrive: {value!r}')

    def test_reference_project_plan_and_connected_restart(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'project'
            copytree(Path('examples/sn01_reference'), source)
            spec = source / 'project.json'
            expected = json.loads((source / 'expected.json').read_bytes())
            with patch.object(builder, '_run', side_effect=AssertionError('compiler started in plan-only mode')):
                plan_file = Path(builder.build(spec, plan_only=True)['plan'])
                second_plan = Path(builder.build(spec, plan_only=True)['plan'])
            self.assertEqual(plan_file.read_bytes(), second_plan.read_bytes())
            plan = json.loads(plan_file.read_bytes())
            self.assertEqual(plan['abi'], {'major': 1, 'minor': 2})
            for filename, digest in plan['sha256'].items():
                self.assertEqual(sha256((plan_file.parent / filename).read_bytes()).hexdigest(), digest)
            self.assertFalse((plan_file.parent / 'project-host').exists())
            bundle = builder.build(spec)
            manifest_path = Path(bundle['manifest'])
            raw, manifest = read_manifest(manifest_path)
            for filename, digest in {'catalog.json': manifest.catalog, 'dataset.json': manifest.dataset,
                                     'logging.json': manifest.logging, 'resources.json': manifest.resources}.items():
                self.assertEqual(plan['sha256'][filename], digest)

            keys = {'operator': 'local-project-operator-key', 'reader': 'local-project-reader-test'}
            credentials = root / 'keys.json'
            credentials.write_text(json.dumps(keys))
            fixture = test_local_project_device.LocalProjectDeviceTest()
            staging_root = root / 'staging'
            with fixture.owner(staging_root, credentials, bundle) as device, Client(device['endpoint']) as client:
                client.hello(device, keys['operator'])
                receipt = stage_bundle(client, manifest_path, declare_sizes=True)['validation']
                self.assertEqual(receipt['scope'], 'HOST_METADATA_ONLY')
                with self.assertRaisesRegex(RemoteError, 'execution admission'):
                    client.call('deploy-activate', manifest=raw.decode())

            with fixture.owner(root, credentials, bundle, variable_rx=True) as device, Client(device['endpoint']) as client:
                client.hello(device, keys['operator'])
                objects = {row['name']: row['object_id'] for row in client.call('catalog')}
                workspace = load_workspace(source / 'project.sysadmin.json')
                signals = (*expected['can'], *expected['stock'])
                self.assertEqual(workspace.displays[0].bindings, tuple(objects[name] for name in signals))
                self.assertEqual(client.call('record-status')['status'], 'OPEN')
                for name in signals:
                    client.call('subscribe', object_id=objects[name])
                for frame in expected['frames']:
                    self.assertTrue(client.call('can-frame', **frame)['accepted'])
                stock = client.call('dataset-list')['working']
                self.wait_for(lambda: client.call('calibration-view', object=objects['App1.MAP'])['lookups'],
                              lambda rows: rows and rows[0]['revision'] == stock and rows[0]['result'] == 9)
                trigger = objects['Monitor.Trigger']
                self.wait_for(lambda: client.call('measure', object_id=trigger)['samples'],
                              lambda rows: any(row['bits'] == 0 and row['quality'] == 1 for row in rows))
                client.call('dataset-freeze', name='stock', base=stock)
                tx = str(uuid4())
                client.call('scalar', tx=tx, base=stock, object=objects['App.Gain'], value=expected['tuned_gain'])
                self.assertEqual(client.call('prepare', tx=tx), 'PREPARED')
                self.assertEqual(client.call('activate', tx=tx), 'APPLIED')
                tuned = client.call('dataset-list')['working']
                client.call('dataset-freeze', name='tuned', base=tuned)

                with Client(device['endpoint']) as telemetry:
                    telemetry.hello(device, keys['reader'])
                    client.call('can-frame', **expected['frames'][0])
                    channel = objects['Monitor.Load']
                    telemetry.call('telemetry-attach', objects=[channel])
                    self.wait_for(lambda: telemetry.call('telemetry-poll')['observations'][channel]['samples'],
                                  lambda rows: any(row['bits'] == 0x402a000000000000 for row in rows))
                self.wait_for(lambda: client.call('measure', object_id=trigger)['samples'],
                              lambda rows: any(row['bits'] == 1 and row['quality'] == 1 for row in rows))
                self.wait_for(lambda: client.call('record-status').get('last_retention_operation'),
                              lambda status: status is not None)
                # This fast run intentionally closes before the 60-second post-trigger horizon.
                stopped = client.call('record-stop')
                self.assertEqual(stopped['status'], 'INCOMPLETE', stopped)
                session, = client.call('session-list')
                download(client, session, root / 'download')

            recovered = open_session(root / 'download')
            self.assertEqual(recovered.status, 'INCOMPLETE')
            self.assertIn('load-1', recovered.metadata['retention']['events'])
            values = {name: set() for name in signals}
            events, traces, buses = [], [], set()
            for item in recovered.manifest['segments']:
                recording = Mdf(str(recovered.segment(item)), convert_after_read=False)
                for name in values.keys() & recording.keys():
                    values[name].update(recording.get_channel_data(name))
                if 'CAN_DataFrame.BusChannel' in recording:
                    buses.update(recording.get_channel_data('CAN_DataFrame.BusChannel'))
                if 'System.Event.RecordV1' in recording:
                    events.extend(bytes(row) for row in recording.get_channel_data('System.Event.RecordV1'))
                if 'Calibration.Lookup.RecordV1' in recording:
                    traces.extend(bytes(row) for row in recording.get_channel_data('Calibration.Lookup.RecordV1'))
            self.assertEqual(buses, {0, 1, 2, 3})
            for table in (expected['can'], expected['stock'], expected['tuned']):
                for name, value in table.items():
                    self.assertIn(value, values[name])
            self.assertTrue(any(row[:32].hex() == tuned for row in traces))
            self.assertEqual([revision for _, revision in checkpoints_from_events(events)], [stock, tuned])

            with fixture.owner(root, credentials, bundle, startup_dataset='tuned') as restarted:
                self.assertNotEqual(restarted['boot'], device['boot'])
                with Client(restarted['endpoint']) as client:
                    client.hello(restarted, keys['reader'])
                    self.assertEqual(client.call('dataset-list')['working'], tuned)
                    self.assertEqual(client.call('dataset-list')['named'], {'stock': stock, 'tuned': tuned})
                    self.wait_for(lambda: client.call('calibration-view', object=objects['App1.MAP'])['lookups'],
                                  lambda rows: rows and rows[0]['revision'] == tuned
                                  and rows[0]['result'] == expected['map_result_tuned'])
