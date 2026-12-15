"""Exercise the same Engineering endpoints on a locally authorized authored bundle."""
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from uuid import uuid4
from unittest.mock import patch

from mdfreader import Mdf

from engineering.network.client import Client, RemoteError
from engineering.network.discovery import probe
from engineering.common.deployment_review import read_manifest, stage_bundle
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
            with self.owner(root, credentials, bundle) as device:
                candidate = self.exercise(root, device, keys)
            with self.owner(root, credentials, bundle) as restarted:
                with Client(restarted['endpoint']) as client:
                    with self.assertRaises(RemoteError):
                        client.hello(device, keys['operator'])
                    client.hello(restarted, keys['operator'])
                    status = client.call('deploy-stage', manifest=candidate.read_text())
                    self.assertTrue(all(row['state'] == 'VERIFIED' for row in status.values()))
                    self.assertEqual(client.call('deploy-status')['state'], 'IDLE')

    @contextmanager
    def owner(self, root, credentials, bundle):
        with subprocess.Popen([sys.executable, '-m', 'engineering.network.host', '--root',
                               str(root / 'device'), '--credentials', str(credentials),
                               '--authored-project-staging', '--trusted-local-project', bundle['manifest'],
                               '--project-rx-payload', '0204000000000000'],
                              stdout=subprocess.PIPE, text=True) as host:
            try:
                self.assertTrue(select.select([host.stdout], [], [], 5)[0])
                device = json.loads(host.stdout.readline())
                self.assertEqual(probe(device['endpoint']), device)
                yield device
            finally:
                host.terminate()
                host.wait(timeout=10)
            self.assertEqual(host.returncode, 0)

    def exercise(self, root, device, keys):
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
        candidate = self.stage_interrupted_candidate(root, device, keys)
        with desktop.connect(discovered, keys['operator']) as operator:
            objects = {row['name']: row['object_id'] for row in operator.call('catalog')}
            self.assertEqual(set(objects), {'App.Output', 'App.Gain', 'CAN.Input'})
            output = objects['App.Output']
            with self.assertRaises(RemoteError):
                operator.call('subscribe', object_id=objects['CAN.Input'])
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
            result = stage_bundle(operator, candidate, declare_sizes=True)
            self.assertEqual(result['validation_scope'], 'HOST_METADATA_ONLY')
            self.assertFalse(result['activation_available'])
            raw, manifest = read_manifest(candidate)
            _, firmware, _ = manifest.components[0]
            with self.assertRaisesRegex(RemoteError, 'conflicts with verified component'):
                operator.call('deploy-upload', manifest=raw.decode(), digest=firmware, offset=0, hex='00')
            self.assertFalse((root / 'candidate-started').exists())
            with self.assertRaisesRegex(RemoteError, 'execution admission'):
                operator.call('deploy-activate', manifest=candidate.read_text(), expected_generation=0)
            self.assertEqual(operator.call('deploy-status')['state'], 'IDLE')
            self.assertEqual(operator.call('record-status')['status'], 'OPEN')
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
        if importlib.util.find_spec('PySide6') is not None:
            self.exercise_desktop(root, device, keys, output)
        return candidate

    def stage_interrupted_candidate(self, root, device, keys):
        project_dir = root / 'candidate'
        project_dir.mkdir()
        project = create(project_dir)
        config = json.loads(project.read_bytes())
        config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()), message='Intel', signal='Value')
        project.write_text(json.dumps(config))
        source = project_dir / 'app.c'
        marker = json.dumps(str(root / 'candidate-started'))
        source.write_text('#include <stdio.h>\n' + source.read_text().replace(
            '    return vclp_get_api_v1(ctx)', f'    FILE* marker = fopen({marker}, "w");\n'
            '    if (marker) fclose(marker);\n    return vclp_get_api_v1(ctx)'))
        candidate = Path(build(project)['manifest'])
        raw, manifest = read_manifest(candidate)
        text = raw.decode()
        sizes = {digest: (candidate.parent / digest).stat().st_size
                 for digest in {*manifest.references(), manifest.catalog}}
        firmware = manifest.components[0][1]
        with Client(device['endpoint']) as client:
            client.hello(device, keys['reader'])
            with self.assertRaises(RemoteError):
                client.call('deploy-stage', manifest=text, sizes=sizes)
        with Client(device['endpoint']) as client:
            client.hello(device, keys['operator'])
            incompatible = json.loads(raw) | {'abi': {'major': 2, 'minor': 0}}
            with self.assertRaisesRegex(RemoteError, 'Host project bundle'):
                client.call('deploy-stage', manifest=json.dumps(incompatible), sizes=sizes)
            with self.assertRaisesRegex(RemoteError, 'admission'):
                client.call('deploy-stage', manifest=text, sizes=sizes | {firmware: 9 * 1024 * 1024})
            client.call('deploy-stage', manifest=text, sizes=sizes)
            with self.assertRaisesRegex(RemoteError, 'Incomplete component'):
                client.call('deploy-validate', manifest=text)
            with (candidate.parent / firmware).open('rb') as binary:
                prefix = binary.read(128).hex()
            client.call('deploy-upload', manifest=text, digest=firmware, offset=0, hex=prefix)
        with Client(device['endpoint']) as client:
            client.hello(device, keys['operator'])
            self.assertEqual(client.call('deploy-stage', manifest=text)[firmware]['received'], 128)
        return candidate

    def exercise_desktop(self, root, device, keys, output):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication

        from engineering.sysinspect.session_recording import SessionRecording
        from engineering.ui.desktop_services import identity
        from engineering.ui.qt_desktop import FindSys, SysAdmin
        from engineering.ui.qt_inspect import SysInspect
        from engineering.ui.workspace import DisplayConfig

        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)
        address = ':'.join(map(str, device['endpoint']))

        def wait(predicate):
            deadline = monotonic() + 8
            while monotonic() < deadline:
                app.processEvents()
                if predicate():
                    return
                sleep(.01)
            self.fail('Authored project desktop request did not complete')

        finder = FindSys(address=address, layout=root / 'find.ini')
        self.addCleanup(finder.close)
        finder.refresh()
        wait(lambda: len(finder.rows) == 1)
        admin = SysAdmin(address=address, expected=identity(finder.rows[0][1]), layout=root / 'admin.ini')
        self.addCleanup(admin.close)
        admin.show()
        admin.key.setText(keys['operator'])
        admin.connect_device()
        wait(lambda: output in admin.model.nodes)
        project_dir = root / 'gui-candidate'
        project_dir.mkdir()
        with patch('engineering.ui.qt_desktop.QFileDialog.getExistingDirectory', return_value=str(project_dir)):
            admin.new_project()
        wait(lambda: admin.project_path is not None)
        config = json.loads(admin.project_editor.toPlainText())
        config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()), message='Intel', signal='Value')
        admin.project_editor.setPlainText(json.dumps(config))
        admin.save_project()
        wait(lambda: not admin.pending)
        admin.build_project()
        wait(lambda: admin.project_result is not None)
        admin.manifest.setText(admin.project_result['manifest'])
        admin.stage_project_bundle()
        wait(lambda: 'HOST_METADATA_ONLY' in admin.deployment.toPlainText())
        display = admin.create_display(DisplayConfig.create('Numeric', 'Authored output', [output]))
        display.dock.show()
        display.start()
        wait(lambda: display.active and display.last.get(output, (None,))[0] == 11)
        inspector = SysInspect(address=address, layout=root / 'inspect.ini')
        self.addCleanup(inspector.close)
        inspector.open_recording(root / 'download')
        wait(lambda: isinstance(inspector.path, SessionRecording))
        self.assertIn('App.Output', {channel.name for channel in inspector.channels})
        for window in (inspector, admin, finder):
            window.close()
            wait(lambda: window.closed)
