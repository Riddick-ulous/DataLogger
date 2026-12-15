"""Exercise the same Engineering endpoints on a locally authorized authored bundle."""
import json
from pathlib import Path
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from uuid import uuid4

from mdfreader import Mdf

from engineering.network.client import Client, RemoteError
from engineering.network.discovery import probe
from engineering.sysadmin.project import build, create
from engineering.sysinspect.download import download
from engineering.sysinspect.relay import Relay
from engineering.ui.desktop_services import DesktopServices, device_record


class LocalProjectDeviceTest(unittest.TestCase):
    def test_authored_catalog_calibration_measurement_and_recording_over_loopback(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            authored = root / 'authored'
            authored.mkdir()
            project = create(authored)
            source = authored / 'app.c'
            source.write_text(source.read_text().replace('value *= gain;', 'value = value * gain + 3;'))
            spec = json.loads(project.read_bytes())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()), message='Intel',
                        signal='Value', gain=2, period_ns=20_000_000, log_interval_ns=40_000_000)
            project.write_text(json.dumps(spec))
            bundle = build(project)
            keys = {'operator': 'local-project-operator-key', 'reader': 'local-project-reader-key-01'}
            credentials = root / 'keys.json'
            credentials.write_text(json.dumps(keys))
            with subprocess.Popen([sys.executable, '-m', 'engineering.network.host', '--root',
                                   str(root / 'device'), '--credentials', str(credentials),
                                   '--trusted-local-project', bundle['manifest'],
                                   '--project-rx-payload', '0204000000000000'],
                                  stdout=subprocess.PIPE, text=True) as host:
                try:
                    self.assertTrue(select.select([host.stdout], [], [], 5)[0])
                    device = json.loads(host.stdout.readline())
                    self.assertEqual(probe(device['endpoint']), device)
                    self.exercise(root, device, keys, bundle)
                finally:
                    host.terminate()
                    host.wait(timeout=10)
                self.assertEqual(host.returncode, 0)

    def exercise(self, root, device, keys, bundle):
        from struct import unpack

        def value(row):
            return unpack('<d', row['bits'].to_bytes(8, 'little'))[0]

        def expect_sample(poll, expected):
            deadline = monotonic() + 4
            while monotonic() < deadline:
                for sample in poll():
                    if value(sample) == expected:
                        return sample
                sleep(.02)
            self.fail(f'Application did not publish {expected}')

        desktop = DesktopServices()
        discovered = device_record(device)
        with desktop.connect(discovered, keys['operator']) as operator:
            objects = {row['name']: row['object_id'] for row in operator.call('catalog')}
            self.assertEqual(set(objects), {'App.Output', 'App.Gain', 'CAN.Input'})
            output = objects['App.Output']
            base = operator.call('status')['active_revision']
            monitor = operator.call('can-observe', bus=0, identifier=801)
            self.assertTrue(monitor['frames'])
            self.assertEqual(monitor['frames'][-1]['payload'], '0204000000000000')
            operator.call('record-start', name='authored')
            operator.call('subscribe', object_id=output)
            old = expect_sample(lambda: operator.call('measure', object_id=output)['samples'], 7)
            # Let the 40 ms logging table sample the initial calibration.
            deadline = monotonic() + 2
            while monotonic() < deadline:
                recent = expect_sample(lambda: operator.call('measure', object_id=output)['samples'], 7)
                if recent['commit'] >= old['commit'] + 4:
                    break
            else:
                self.fail('Project did not advance while recording')
            with Client(device['endpoint']) as stale:
                with self.assertRaises(RemoteError):
                    stale.hello(device | {'generation': 2}, keys['reader'])
            with desktop.connect(discovered, keys['reader']) as reader:
                with self.assertRaises(RemoteError):
                    reader.call('scalar', tx=str(uuid4()), base=base, object=objects['App.Gain'], value=4)
            # The trusted local owner is the only execution entry point.
            with self.assertRaises(RemoteError):
                operator.call('deploy-stage', manifest=Path(bundle['manifest']).read_text())
            tx = str(uuid4())
            operator.call('scalar', tx=tx, base=base, object=objects['App.Gain'], value=4)
            operator.call('prepare', tx=tx)
            operator.call('activate', tx=tx)
            changed = expect_sample(lambda: operator.call('measure', object_id=output)['samples'], 11)
            self.assertGreater(changed['commit'], old['commit'])

        relay = Relay(device, keys['reader'], [output], group='239.42.0.45', interface='127.0.0.1', port=7450)
        try:
            live = expect_sample(lambda: relay.pump()[output]['samples'], 11)
            self.assertGreater(live['commit'], changed['commit'])
        finally:
            relay.close()

        with desktop.connect(discovered, keys['operator']) as reconnected:
            self.assertEqual(reconnected.call('record-status')['status'], 'OPEN')
            reconnected.call('subscribe', object_id=output)
            after = expect_sample(lambda: reconnected.call('measure', object_id=output)['samples'], 11)
            self.assertGreater(after['commit'], live['commit'])
            self.assertEqual(reconnected.call('record-stop')['status'], 'COMPLETE')
        with desktop.connect(discovered, keys['reader']) as reader:
            session, = reader.call('session-list')
            download(reader, session, root / 'download')
        values = set()
        raw = []
        for segment in (root / 'download').glob('*.mf4'):
            data = Mdf(str(segment), convert_after_read=False)
            if 'App.Output' in data:
                values.update(data.get_channel_data('App.Output'))
            if 'CAN_DataFrame.DataBytes' in data:
                raw.extend(bytes(item)[:8] for item in data.get_channel_data('CAN_DataFrame.DataBytes'))
        self.assertEqual(values, {7, 11})
        self.assertTrue(raw)
        self.assertEqual(set(raw), {bytes.fromhex('0204000000000000')})
