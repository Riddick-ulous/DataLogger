"""Explicit admission for a bounded but wider authored logging project."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase

from mdfreader import Mdf

from engineering.network.client import Client, RemoteError
from engineering.sysadmin.project import build, create
from engineering.sysinspect.download import download
import test_local_project_device


class LargeAuthoredLoggingTest(TestCase):
    def test_wide_can_observations_with_independent_logging_admission(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'project'
            source.mkdir()
            project = create(source)
            (source / 'wide.dbc').write_text('BO_ 803 Bulk: 64 ECU\n' + ''.join(
                f' SG_ Value{index} : {8 * index}|8@1+ (1,0) [0|255] "" ECU\n'
                for index in range(31)))
            config = json.loads(project.read_bytes())
            config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                          message='Intel', signal='Value',
                          period_ns=50_000_000, log_interval_ns=50_000_000,
                          rx_profile={'signal_limit': 32, 'max_age_ns': 2_000_000_000},
                          streaming={'measurement_slots': 1},
                          extra_rx=[{'dbc': 'wide.dbc', 'bus': 2, 'message': 'Bulk', 'signal': f'Value{index}'}
                                    for index in range(31)])
            project.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError, 'channel admission'):
                build(project)
            config['log_channel_limit'] = 33
            project.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError, 'storage rate admission'):
                build(project)
            config['log_rate_limit'] = 660
            project.write_text(json.dumps(config))
            bundle = build(project)
            keys = {'operator': 'local-project-operator-key', 'reader': 'local-project-reader-test'}
            credentials = root / 'keys.json'
            credentials.write_text(json.dumps(keys))
            fixture = test_local_project_device.LocalProjectDeviceTest()
            with fixture.owner(root, credentials, bundle, variable_rx=True) as device, Client(device['endpoint']) as client:
                client.hello(device, keys['operator'])
                objects = {row['name']: row['object_id'] for row in client.call('catalog')}
                client.call('subscribe', object_id=objects['CAN.Input32'])
                with self.assertRaisesRegex(RemoteError, 'Measurement subscription budget'):
                    client.call('subscribe', object_id=objects['CAN.Input31'])
                client.call('record-start', name='wide')
                client.call('can-frame', bus=2, id=803, dlc=15, flags=4,
                            payload=(bytes(range(1, 32)) + bytes(33)).hex())
                deadline = monotonic() + 4
                while monotonic() < deadline:
                    samples = client.call('measure', object_id=objects['CAN.Input32'])['samples']
                    if any(row['bits'] == 0x403f000000000000 and row['quality'] == 1 for row in samples):
                        break
                    sleep(.02)
                else:
                    self.fail('The widest observation did not reach Measurement')
                status = client.call('record-stop')
                self.assertEqual(status['status'], 'COMPLETE', status)
                self.assertEqual(status['dropped_observations'], 0)
                session, = client.call('session-list')
                download(client, session, root / 'download')
            names = [f'CAN.Input{index}' for index in range(2, 33)]
            values = {name: set() for name in names}
            for path in (root / 'download').glob('*.mf4'):
                recording = Mdf(str(path), convert_after_read=False)
                for name in values.keys() & recording.keys():
                    quality = recording.get_channel_data(f'{name}.Quality')
                    values[name].update(value for value, flag in zip(recording.get_channel_data(name), quality)
                                        if int(flag) == 1)
            self.assertEqual(values, {name: {number} for number, name in enumerate(names, 1)})
