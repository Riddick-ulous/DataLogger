"""Exercise the same Engineering endpoints on a locally authorized authored bundle."""
from contextlib import contextmanager
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import select
import subprocess
import sys
from tempfile import gettempdir
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from uuid import uuid4
from unittest.mock import patch

from mdfreader import Mdf

from engineering.network.client import Client, RemoteError
from engineering.network.discovery import probe
from engineering.network.project_host import open_project_device
from engineering.common.deployment_review import read_manifest, stage_bundle
from engineering.sysadmin.project import build, create
from engineering.sysinspect.download import download
from engineering.sysinspect.relay import Relay
from engineering.ui.desktop_services import DesktopServices, device_record


def native_writer_path(environment, executable):
    configured = os.environ.get(environment)
    if configured:
        path = Path(configured).expanduser().resolve()
        if path.is_file() and os.access(path, os.X_OK):
            return path
        raise RuntimeError(f'{environment} does not name an executable: {path}')
    root = Path(__file__).resolve().parents[2]
    candidates = (root / 'build/host' / executable, root / 'out/native' / executable,
                  Path(gettempdir()) / executable)
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return path.resolve()
    raise RuntimeError(f'Native writer {executable} unavailable; set {environment} to its qualified build')


class LocalProjectDeviceTest(unittest.TestCase):
    def test_native_mandatory_only_recording_then_user_recording(self):
        from asammdf import MDF
        from services.session.library import open_session

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'authored'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_text())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value')
            project.write_text(json.dumps(spec))
            bundle = build(project)
            profile_writer = native_writer_path('VCLP_NATIVE_PROFILE_B_WRITER', 'vclp-native-dp-b')
            can_writer = native_writer_path('VCLP_NATIVE_CAN_WRITER', 'vclp-native-dp-can')
            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000'), native_writer=profile_writer,
                                     native_can_writer=can_writer) as host:
                mandatory_path = root / 'mandatory-only'
                opened = host.call('record-start', {
                    'path': str(mandatory_path), 'backend': 'native', 'profile': 'A',
                    'objects': [], 'raw_can': True}, engineering=host.engineering)
                self.assertEqual(opened['status'], 'OPEN')
                self.assertTrue(host.native_recording.mandatory_only)
                self.assertFalse((mandatory_path / 'capture.tsv').exists())
                self.assertFalse((mandatory_path / 'capture.fifo').exists())
                self.assertIsNone(host.native_recording.writer)
                self.assertEqual(host.native_recording.selected_channels, 0)
                self.assertEqual(host.native_recording.reserved_rate, 0)
                from base64 import b64decode
                from services.session.transfer import transfer
                download = {}
                active_files = transfer(
                    root, 'session-files',
                    {'name': 'mandatory-only', 'identity': opened['session_id'], 'active': True},
                    download, active_writer=host.native_recording)
                active_names = {item['name'] for item in active_files}
                self.assertTrue(any(name.startswith('dataset-') for name in active_names))
                self.assertNotIn('capture-plan.json', active_names)
                self.assertNotIn('capture.fifo', active_names)
                dataset_file = next(item for item in active_files if item['name'].startswith('dataset-'))
                active_chunk = transfer(
                    root, 'session-read', {'name': 'mandatory-only', 'identity': opened['session_id'],
                                           'artifact': dataset_file['name'], 'sha256': dataset_file['sha256'],
                                           'offset': 0}, download)
                self.assertEqual(b64decode(active_chunk),
                                 (mandatory_path / dataset_file['name']).read_bytes())

                host.call('frame', {}, engineering=host.engineering)
                from simulation.transports.virtual_can import BusProfile, VirtualCan
                virtual_can = VirtualCan(911, [BusProfile(500_000, 2_000_000, 8)] * 4,
                                       {(1, 801, False): 'restbus'})
                event_time = host.tick + 2
                virtual_can.schedule_bus_state(0, event_time, off=True)
                state_event = next(event for event in virtual_can.advance(event_time)
                                   if event.state == 'BUS_OFF_ENTER')
                host.sil_transport = virtual_can
                host.record_sil_bus_transition(state_event)
                # Fill the existing bounded VirtualCan TX queue on another
                # bus and submit one more frame. Persist its actual native
                # drop event with the event's source timestamp and request ID.
                from core.can.frame import CanFrame
                for _ in range(9):
                    drop_event = virtual_can.submit(
                        1, 'restbus', CanFrame(801, bytes(8), 8), event_time, event_time + 10_000_000)
                self.assertEqual(drop_event.state, 'DROPPED')
                host.record_sil_bus_transition(drop_event)
                host.process.receive(0, 801, bytes.fromhex('0204000000000000'), 0,
                                     host.process.sample_time)
                status = host.call('record-stop', {}, engineering=host.engineering)
                self.assertEqual(status['status'], 'COMPLETE', status)
                self.assertEqual(status['values'], 0)
                self.assertEqual(status['mandatory_streams']['system_core'], 'CONNECTED')
                self.assertEqual(status['mandatory_streams']['calibration_events'], 'CONNECTED')
                self.assertEqual(status['mandatory_streams']['lifecycle_events'], 'CONNECTED')
                self.assertEqual(status['raw_can']['records'], 2)
                manifest = json.loads((mandatory_path / 'manifest.json').read_bytes())
                self.assertEqual(manifest['segments'], [])
                names = {item['name'] for item in manifest['mandatory_artifacts']}
                self.assertTrue({'system-core.mf4', 'calibration-events.mf4',
                                 'logging-events.mf4', 'system-events.mf4', 'raw-can.mf4'} <= names)
                self.assertFalse(any(path.name.startswith('segment_') for path in mandatory_path.iterdir()))
                with MDF(mandatory_path / 'system-core.mf4') as core:
                    self.assertGreater(len(core.get('CaptureNs', raw=True).samples), 0)
                with MDF(mandatory_path / 'calibration-events.mf4') as cald:
                    self.assertEqual(len(cald.get('System.Event.RecordV1', raw=True).samples), 1)
                with MDF(mandatory_path / 'raw-can.mf4') as raw:
                    self.assertEqual(raw.get('CAN_DataFrame.ID', raw=True).samples.tolist(), [801, 801])
                with MDF(mandatory_path / 'system-events.mf4') as events:
                    from core.diagnostics.events import RECORD
                    values = events.get('System.Event.RecordV1', raw=True).samples
                    decoded = [RECORD.unpack(bytes(value)) for value in values]
                    self.assertEqual([row[2] for row in decoded], [6, 5])
                    self.assertTrue(all(row[9] == bytes.fromhex(host.boot) for row in decoded))
                    self.assertEqual((decoded[0][17], decoded[0][18]), (1, 3))
                    self.assertEqual((decoded[1][17], decoded[1][18]), (9, 9))
                    self.assertEqual(decoded[1][7], event_time)
                closed = transfer(root, 'session-list', {}, {})
                verified_mandatory = open_session(mandatory_path)
                self.assertEqual(verified_mandatory.status, 'COMPLETE',
                                 (verified_mandatory.scan, verified_mandatory.report))
                self.assertEqual(next(row['status'] for row in closed if row['name'] == 'mandatory-only'),
                                 'COMPLETE', closed)
                mandatory_manifest = json.loads((mandatory_path / 'manifest.json').read_bytes())
                self.assertEqual(mandatory_manifest['session_id'], opened['session_id'])
                self.assertEqual(mandatory_manifest['run_counter'], 1)
                closed_files = transfer(
                    root, 'session-files', {'name': 'mandatory-only', 'identity': opened['session_id']}, {},
                    active_writer=None)
                self.assertTrue({'system-core.mf4', 'calibration-events.mf4', 'raw-can.mf4'} <=
                                {item['name'] for item in closed_files})

                object_id = next(identity for identity in host.native_sources)
                user_path = root / 'user-recording'
                host.call('record-start', {'path': str(user_path), 'backend': 'native',
                                           'profile': 'A', 'objects': [object_id], 'block_count': 4},
                          engineering=host.engineering)
                host.process.sample(0, 801, bytes.fromhex('0208000000000000'))
                user_status = host.call('record-stop', {}, engineering=host.engineering)
                self.assertEqual(user_status['status'], 'COMPLETE', user_status)
                self.assertGreater(user_status['values'], 0)
                user_manifest = json.loads((user_path / 'manifest.json').read_bytes())
                self.assertEqual(len(user_manifest['segments']), 1)
                self.assertEqual(user_manifest['run_counter'], 2)
                self.assertTrue((user_path / user_manifest['segments'][0]['name']).is_file())

    def test_native_logging_table_periodic_admission_and_generation(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'authored'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_text())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()), message='Intel',
                        signal='Value', period_ns=20_000_000)
            project.write_text(json.dumps(spec))
            bundle = build(project)
            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000'),
                                     native_writer=native_writer_path(
                                         'VCLP_NATIVE_PROFILE_B_WRITER', 'vclp-native-dp-b')) as host:
                object_id = next(identity for identity in host.native_sources
                                 if host.bank.catalog.resolve(host.bank.catalog.handle(identity))['name'] ==
                                 'App.Output')
                table = {'schema': 1, 'generation': 17,
                         'selections': [{'object_id': object_id, 'mode': 'periodic',
                                         'interval_ns': 40_000_000}]}
                path = root / 'logging-table'
                unsupported = {'schema': 1, 'generation': 18,
                               'selections': [{'object_id': object_id, 'mode': 'periodic',
                                               'interval_ns': 40_000_000,
                                               'condition': object_id}]}
                with self.assertRaisesRegex(ValueError, 'conditional or burst|Boolean Catalog'):
                    host.start_recording(root / 'unsupported-table',
                                         {'backend': 'native', 'logging_table': unsupported})
                self.assertIsNone(host.native_recording)
                host.start_recording(path, {'backend': 'native', 'logging_table': table})
                self.assertEqual(host.native_recording.logging_generation, 17)
                capture_plan = json.loads((path / 'capture-plan.json').read_bytes())
                self.assertEqual(capture_plan['logging_table'], table)
                for _ in range(5):
                    host.call('frame', {})
                    host.acquire(host.tick)
                status = host.stop_recording()
                self.assertEqual(status['status'], 'COMPLETE', status)
                manifest = json.loads((path / 'manifest.json').read_bytes())
                self.assertEqual(len(manifest['segments']), 1)
                from asammdf import MDF
                with MDF(path / manifest['segments'][0]['name']) as recorded:
                    values = recorded.get('App.Output', raw=True).samples
                    self.assertGreaterEqual(len(values), 2)
                with MDF(path / 'system-core.mf4') as core:
                    self.assertEqual(core.get('System.Logging.ConfigGeneration', raw=True).samples.tolist(), [17])
                    self.assertEqual(core.get('System.Logging.ConfigGeneration.Quality', raw=True).samples.tolist(), [1])

    def test_publication_status_stays_outside_system_core_sample_list(self):
        from engineering.common.session import EngineeringSession
        from engineering.network.host import HostService

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'authored'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_text())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value')
            project.write_text(json.dumps(spec))
            bundle = build(project)
            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000')) as host:
                service = HostService(host, root / 'service', {'operator': 'test-key'})
                session = EngineeringSession('operator', calibration=host.service, authorize=service.authorize)
                token = host.acquisition.open('operator', expires_ns=10**12, now_ns=host.tick)
                try:
                    before_status = service.status(session)
                    before_samples = service.diagnostics(session)
                    self.assertIsInstance(before_samples, list)
                    self.assertEqual(len(before_samples), 76)
                    self.assertTrue(before_status['metadata']['native_owner']['available'])
                    self.assertEqual(before_status['metadata']['native_owner']['boot'], host.boot)
                    before_core = {sample.name: sample for sample in before_samples}
                    self.assertEqual(before_core['System.Node.0.CpuBusy'].quality, 0)
                    self.assertIn(before_core['System.Can.0.Rx'].quality, (1, 3))
                    self.assertFalse(before_status['metadata']['authored_publication']['active'])

                    service.dispatch(session, token, 'subscribe', {'source': 'Signal.Value1', 'depth': 8})
                    host.call('frame', {})
                    sleep(.005)
                    host.acquire(host.tick)
                    during_status = service.status(session)
                    during_samples = service.diagnostics(session)
                    self.assertTrue(during_status['metadata']['authored_publication']['active'])
                    self.assertTrue(during_status['metadata']['native_owner']['available'])
                    self.assertFalse(during_status['metadata']['authored_publication']['failed'])
                    self.assertEqual(len(during_samples), 76)

                    host.acquisition.close(token)
                    host.sync_native_publications()
                    after_status = service.status(session)
                    after_samples = service.diagnostics(session)
                    self.assertFalse(after_status['metadata']['authored_publication']['active'])
                    self.assertTrue(after_status['metadata']['native_owner']['available'])
                    self.assertEqual(len(after_samples), 76)
                finally:
                    if token in host.acquisition.sessions:
                        host.acquisition.close(token)
                    session.close()

    def test_network_record_start_forwards_only_admitted_native_profile_a_options(self):
        from engineering.common.session import EngineeringSession
        from engineering.network.host import HostService

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'authored'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_text())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value')
            project.write_text(json.dumps(spec))
            bundle = build(project)
            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000')) as host:
                service = HostService(host, root / 'service', {'operator': 'test-key'})
                session = EngineeringSession('operator', calibration=host.service, authorize=service.authorize)
                try:
                    object_id = next(identity for identity, route in host.measurement_ids.items()
                                     if route == host.observation)
                    with patch.object(host, 'call', return_value={'status': 'OPEN', 'backend': 'native'}) as call:
                        result = service.dispatch(session, None, 'record-start', {
                            'command': 'record-start', 'name': 'safe-run', 'backend': 'native', 'objects': [object_id],
                            'raw_can': True, 'online_events': True})
                    self.assertEqual(result['backend'], 'native')
                    forwarded = call.call_args.args[1]
                    self.assertEqual(forwarded['profile'], 'A')
                    self.assertEqual(forwarded['backend'], 'native')
                    self.assertEqual(forwarded['path'], str(root / 'service' / 'recordings' / 'safe-run'))
                    self.assertEqual(forwarded['objects'], [object_id])
                    with patch.object(host, 'call', return_value={'status': 'OPEN', 'backend': 'native'}) as call:
                        service.dispatch(session, None, 'record-start', {
                            'command': 'record-start', 'name': 'periodic-safe', 'backend': 'native',
                            'profile': 'B', 'periodic': True, 'interval_ns': 40_000_000,
                            'phase_ns': 5_000_000, 'objects': [object_id], 'block_count': 4})
                    forwarded = call.call_args.args[1]
                    self.assertEqual((forwarded['profile'], forwarded['periodic'], forwarded['interval_ns']),
                                     ('B', True, 40_000_000))
                    self.assertEqual(forwarded['phase_ns'], 5_000_000)
                    with self.assertRaisesRegex(ValueError, 'unknown or incompatible'):
                        service.dispatch(session, None, 'record-start', {
                            'command': 'record-start', 'name': 'unsafe', 'backend': 'native', 'objects': [],
                            'path': '/tmp/escape'})
                    with self.assertRaisesRegex(ValueError, 'periodic Profile B'):
                        service.dispatch(session, None, 'record-start', {
                            'command': 'record-start', 'name': 'periodic', 'backend': 'native', 'objects': [],
                            'profile': 'B'})
                    with patch.object(host, 'call', return_value={'status': 'OPEN', 'group': 1}) as call:
                        service.dispatch(session, None, 'record-add-group', {
                            'command': 'record-add-group', 'group': 1, 'objects': [object_id],
                            'interval_ns': 100_000_000, 'phase_ns': 25_000_000, 'block_count': 4})
                    forwarded = call.call_args.args[1]
                    self.assertEqual(forwarded['group'], 1)
                    self.assertEqual((forwarded['profile'], forwarded['periodic']), ('B', True))
                    with patch.object(host, 'call', return_value={'status': 'COMPLETE', 'group': 1}) as call:
                        service.dispatch(session, None, 'record-stop-group', {
                            'command': 'record-stop-group', 'group': 1})
                    self.assertEqual(call.call_args.args[1], {'group': 1})
                    with patch.object(host, 'call', return_value={'expires_ns': 123}) as call:
                        service.dispatch(session, None, 'record-renew', {
                            'command': 'record-renew', 'group': 1, 'lease_ns': 100_000_000})
                    self.assertEqual(call.call_args.args[1], {'lease_ns': 100_000_000, 'group': 1})
                    with self.assertRaisesRegex(ValueError, 'invalid native recording group'):
                        service.dispatch(session, None, 'record-add-group', {
                            'command': 'record-add-group', 'group': 4, 'objects': [object_id],
                            'interval_ns': 100_000_000})
                    with self.assertRaisesRegex(ValueError, 'invalid native recording group stop'):
                        service.dispatch(session, None, 'record-stop-group', {
                            'command': 'record-stop-group', 'group': 4})
                    with self.assertRaisesRegex(ValueError, 'invalid native recording renewal'):
                        service.dispatch(session, None, 'record-renew', {
                            'command': 'record-renew', 'group': 4, 'lease_ns': 100_000_000})
                    reader = EngineeringSession('reader', calibration=host.service, authorize=service.authorize)
                    try:
                        with self.assertRaises(PermissionError):
                            service.dispatch(reader, None, 'record-stop-group', {
                                'command': 'record-stop-group', 'group': 1})
                    finally:
                        reader.close()
                finally:
                    session.close()

    def test_nonlinux_project_host_keeps_legacy_measurement_route(self):
        from unittest.mock import patch

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'authored'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_text())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value')
            project.write_text(json.dumps(spec))
            bundle = build(project)
            with patch('engineering.network.project_host.sys.platform', 'win32'):
                with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                         bytes.fromhex('0204000000000000')) as host:
                    token = host.acquisition.open('operator', expires_ns=10**12, now_ns=host.tick)
                    host.acquisition.subscribe(token, host.observation, interval_ns=0, depth=2)
                    host.sync_native_publications()
                    self.assertIsNone(host.native_publication_receiver)
                    host.call('frame', {})
                    rows, dropped = host.acquisition.drain(token, host.observation, now_ns=host.tick)
                    self.assertEqual((len(rows), dropped), (1, 0))

    def test_native_publication_bridge_fans_out_once_and_isolates_measurement_loss(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'authored'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_text())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value', period_ns=20_000_000)
            project.write_text(json.dumps(spec))
            bundle = build(project)
            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000')) as host:
                measurement = host.acquisition.open('operator', expires_ns=10**12, now_ns=host.tick)
                telemetry_token = host.acquisition.open('operator', expires_ns=10**12, now_ns=host.tick)
                from engineering.common.session import EngineeringSession
                from engineering.network.host import HostService
                service = HostService(host, root / 'service', {'operator': 'test-key'})
                session = EngineeringSession('operator', calibration=host.service, authorize=service.authorize)
                object_id = next(identity for identity, route in host.measurement_ids.items()
                                 if route == host.observation)
                service.dispatch(session, measurement, 'subscribe',
                                 {'object_id': object_id, 'depth': 1, 'interval_ns': 0})
                service.dispatch(session, telemetry_token, 'telemetry-attach',
                                 {'objects': [object_id], 'interval_ns': 0})
                previous_commit = host.last_samples[0].commit
                for _ in range(3):
                    host.call('frame', {})
                    # The FIFO writer is asynchronous. This wait only gives the
                    # test receiver a service opportunity; it does not pace the RT task.
                    sleep(.005)
                    host.acquire(host.tick)
                process_status = host.process.publication_status()
                self.assertEqual(process_status['accepted'], 3)
                self.assertEqual(process_status['lost'], 0)
                self.assertEqual(process_status['capacity_bytes'], process_status['depth'] * 2160)
                self.assertEqual(process_status['depth'], 16)
                self.assertLessEqual(process_status['high_water'], process_status['depth'])
                measured_result = service.dispatch(session, measurement, 'measure', {'object_id': object_id})
                measured = [(row.source_ns, row) for row in measured_result['samples']]
                measurement_drops = measured_result['dropped']
                telemetered = service.dispatch(session, telemetry_token, 'telemetry-poll', {})[
                    'observations'][object_id]['samples']
                self.assertEqual(len(measured), 1)
                self.assertEqual(measurement_drops, 2)
                self.assertEqual(len(telemetered), 3)
                self.assertEqual([row.commit for row in telemetered],
                                 [previous_commit + index for index in (1, 2, 3)])
                self.assertEqual([row.release for row in telemetered],
                                 [previous_commit + index for index in (1, 2, 3)])
                self.assertEqual({row.bits for row in telemetered}, {measured[0][1].bits})
                host.acquisition.renew(measurement, expires_ns=host.tick + 1, now_ns=host.tick)
                host.acquisition.renew(telemetry_token, expires_ns=host.tick + 1, now_ns=host.tick)
                host.call('frame', {})
                sleep(.005)
                host.acquire(host.tick)
                self.assertFalse(host.process.publication_status()['active'])

    def test_native_session_rejects_terminal_raw_can_loss_as_complete(self):
        from services.mdf.native_session import raw_can_failed

        self.assertFalse(raw_can_failed({"records": 2, "lost": 0, "terminal_loss": 0}))
        self.assertTrue(raw_can_failed({"records": 2, "lost": 0, "terminal_loss": 1}))
        self.assertTrue(raw_can_failed({"records": 2, "lost": 1, "terminal_loss": 0}))
        self.assertTrue(raw_can_failed({"records": 0, "lost": 0, "terminal_loss": 0,
                                        "writer_exit": 3}))

    def test_authored_capture_lease_tracks_native_owner_generation(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from engineering.cli.__main__ import HostClient

        boot = 'b' * 32
        expected = []

        class Acquisition:
            def admitted(self, token, source, owner, *, now_ns):
                expected.append((token, source, owner, now_ns))
                return (source, owner) == (('committed', 1), (boot, 1))

        host = object.__new__(HostClient)
        host.native_recording = SimpleNamespace(authored_task=33)
        host.record_groups = {1: (SimpleNamespace(authored_task=34), 2, ('unused',))}
        host.recorder = 1
        host.record_source = ('committed', 1)
        host.active_record_sources = (('catalog-output', 7),)
        host.boot, host.tick = boot, 900
        host.acquisition = Acquisition()
        host.stop_recording = Mock()
        host._stop_group = Mock()

        host._expire_native_recording()

        self.assertEqual(expected, [(1, ('committed', 1), (boot, 1), 900),
                                    (2, ('committed', 1), (boot, 1), 900)])
        host.stop_recording.assert_not_called()
        host._stop_group.assert_not_called()

    def test_authored_native_core_counters_report_owner_and_bus_activity(self):
        from engineering.sysadmin.project_process import open_local_project

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'authored'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_text())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()), message='Intel',
                        signal='Value', period_ns=20_000_000)
            project.write_text(json.dumps(spec))
            bundle = build(project)
            with open_local_project(bundle['manifest']) as (process, dataset):
                before = process.core_counters()
                self.assertEqual(before['boot'], process.boot)
                self.assertEqual(before['can_rx'], (0, 0, 0, 0))
                before_snapshot = process.core_snapshot()
                self.assertEqual(before_snapshot['version'], 1)
                self.assertEqual(before_snapshot['boot'], process.boot)
                self.assertEqual(before_snapshot['generation'], 0)
                self.assertEqual(before_snapshot['publication_generation'], process.publication_generation)
                self.assertTrue(before_snapshot['started'])
                self.assertGreater(before_snapshot['monotonic_ns'], 0)
                self.assertIn((9, 0), before_snapshot['tasks'])
                self.assertEqual(len(before_snapshot['core_releases']), 4)
                capture = root / 'native-raw'
                profile_writer = native_writer_path('VCLP_NATIVE_PROFILE_B_WRITER', 'vclp-native-dp-b')
                can_writer = native_writer_path('VCLP_NATIVE_CAN_WRITER', 'vclp-native-dp-can')
                output_id = next(row['object_id'] for row in json.loads(process.catalog.export())['objects']
                                 if row['name'] == 'App.Output')
                handle = process.catalog.handle(output_id)
                task, _ = process.capture_task_for((handle,))
                from services.mdf.native_core import LinuxNodeMetrics
                from services.mdf.native_session import NativeSession
                from engineering.cli.__main__ import HostClient
                from simulation.transports.virtual_can import BusProfile, VirtualCan
                virtual_can = VirtualCan(31, [BusProfile(500_000, 2_000_000, 8)] * 4, {})
                virtual_can.schedule_bus_state(0, 1, off=True)
                tuple(virtual_can.advance(1))
                provider_host = object.__new__(HostClient)
                provider_host.bank = process
                provider_host.tick = process.sample_time
                provider_host.sil_transport = virtual_can
                provider_host.sil_tx_counts = [0] * 4
                provider_host.linux_core_metrics = LinuxNodeMetrics()
                recording = NativeSession(capture, profile_writer, process, (handle,), dataset,
                                          process.boot, 0, process.sample_time, profile='A',
                                          can_writer=can_writer, authored_task=task, block_count=4,
                                          linux_metrics=LinuxNodeMetrics(),
                                          provider_observations=provider_host.core_provider_observations)
                native_rows = [process.sample(0, 801, bytes.fromhex('0204000000000000'))]
                with self.assertRaisesRegex(RuntimeError, 'RX rejected'):
                    process.receive(0, 902, bytes(range(9)), 4, process.sample_time + 1)
                process.receive(0, 901, b'', 0, process.sample_time + 1)
                native_rows.append(process.sample(0, 900, b'\xab'))  # unmatched DBC ID still reaches raw capture
                recording.sample_core(process.sample_time)
                provider_host.native_recording = recording
                provider_host.writer = None
                provider_host.logging_capture = None
                live_diagnostics = {item.name: item for item in provider_host.core_diagnostics()}
                self.assertEqual(live_diagnostics['System.Logging.SessionId'].value,
                                 recording.session_id.bytes)
                self.assertEqual(live_diagnostics['System.Logging.State'].value, 2)
                status = recording.close(now_ns=process.sample_time + 1)
                self.assertEqual(status['status'], 'COMPLETE', status)
                self.assertEqual(status['raw_can']['records'], 3)
                plan = json.loads((capture / 'capture-plan.json').read_bytes())
                self.assertEqual((plan['source']['boot'], plan['source']['generation']),
                                 (process.boot, before['generation']))
                self.assertEqual(plan['source']['recording_session_id'], plan['recording_session_id'])
                core_index = json.loads((capture / 'system-core-index.json').read_bytes())
                self.assertEqual(core_index['recording_session_id'], plan['recording_session_id'])
                self.assertEqual(status['mandatory_streams']['system_core'], 'CONNECTED')
                self.assertEqual(status['mandatory_streams']['raw_can'], 'CONNECTED')
                manifest = json.loads((capture / 'manifest.json').read_bytes())
                self.assertEqual(len(manifest['segments']), 1)
                user_mdf = Mdf(str(capture / manifest['segments'][0]['name']), convert_after_read=False)
                from struct import unpack
                expected_values = [unpack('<d', row[0].bits.to_bytes(8, 'little'))[0] for row in native_rows]
                self.assertEqual(user_mdf.get_channel_data('App.Output').tolist(), expected_values)
                self.assertEqual(user_mdf.get_channel_data('App.Output.Quality').tolist(), [1, 1])
                raw_mdf = Mdf(str(capture / 'raw-can.mf4'), convert_after_read=False)
                self.assertEqual(list(map(int, raw_mdf.get_channel_data('CAN_DataFrame.ID'))), [801, 901, 900])
                from asammdf import MDF
                with MDF(capture / 'raw-can.mf4') as independent, MDF(capture / 'system-core.mf4') as core:
                    self.assertEqual(independent.get('CAN_DataFrame.DataLength', raw=True).samples.tolist(), [8, 0, 1])
                    payloads = independent.get('CAN_DataFrame.DataBytes', raw=True).samples
                    self.assertEqual(bytes(payloads[1])[:0], b'')
                    self.assertEqual(bytes(payloads[2])[:1], b'\xab')
                    self.assertEqual(core.get('System.Can.0.Rx', raw=True).samples.tolist(), [3])
                    self.assertEqual(core.get('System.Can.0.Rx.Quality', raw=True).samples.tolist(), [1])
                    self.assertEqual(core.get('System.Can.0.Rx.SourceNs', raw=True).samples.tolist(),
                                     [process.sample_time])
                    self.assertEqual(core.get('System.Node.0.State', raw=True).samples.tolist(), [3])
                    self.assertEqual(core.get('System.Node.0.State.Quality', raw=True).samples.tolist(), [1])
                    self.assertEqual(core.get('System.Core.0.DeadlineMiss.Quality', raw=True).samples.tolist(), [1])
                    self.assertEqual(core.get('System.Node.1.State.Quality', raw=True).samples.tolist(), [0])
                    self.assertEqual(core.get('System.Logging.State', raw=True).samples.tolist(), [2])
                    self.assertEqual(core.get('System.Logging.State.Quality', raw=True).samples.tolist(), [1])
                    self.assertEqual(core.get('System.Logging.SessionId.Quality', raw=True).samples.tolist(), [1])
                    session_bytes = bytes(core.get('System.Logging.SessionId', raw=True).samples[0])
                    self.assertEqual(session_bytes, recording.session_id.bytes)
                    self.assertEqual(core.get('System.Logging.Committed', raw=True).samples.tolist(), [0])
                    self.assertEqual(core.get('System.Logging.Committed.Quality', raw=True).samples.tolist(), [1])
                    self.assertEqual(core.get('System.Logging.PendingBytes.Quality', raw=True).samples.tolist(), [0])
                    self.assertEqual(core.get('System.Logging.Armed.Quality', raw=True).samples.tolist(), [0])
                    self.assertGreater(int(core.get('System.Logging.FreeSpace', raw=True).samples[0]), 0)
                    self.assertEqual(core.get('System.Logging.FreeSpace.Quality', raw=True).samples.tolist(), [1])
                    self.assertEqual(core.get('System.Node.0.RamUsed.Quality', raw=True).samples.tolist(), [1])
                    self.assertGreater(int(core.get('System.Node.0.RamUsed', raw=True).samples[0]), 0)
                    self.assertEqual(core.get('System.Storage.State.Quality', raw=True).samples.tolist(), [1])
                    self.assertEqual(core.get('System.Can.0.State', raw=True).samples.tolist(), [3])
                    self.assertEqual(core.get('System.Can.0.State.Quality', raw=True).samples.tolist(), [1])
                    self.assertEqual(core.get('System.Can.0.Errors', raw=True).samples.tolist(), [1])
                    self.assertEqual(core.get('System.Can.0.Errors.Quality', raw=True).samples.tolist(), [1])
                    for bus in range(4):
                        self.assertEqual(core.get(f'System.Can.{bus}.Tx.Quality', raw=True).samples.tolist(), [1])
                        self.assertEqual(core.get(f'System.Can.{bus}.Errors.Quality', raw=True).samples.tolist(), [1])
                        self.assertEqual(core.get(f'System.Can.{bus}.Drops.Quality', raw=True).samples.tolist(), [1])
                        self.assertEqual(core.get(f'System.Can.{bus}.State.Quality', raw=True).samples.tolist(), [1])
                    self.assertEqual(core.get('System.Can.0.Errors', raw=True).samples.tolist(), [1])
                    self.assertEqual(core.get('System.Can.1.Errors', raw=True).samples.tolist(), [0])
                    self.assertEqual(core.get('System.Can.0.Drops', raw=True).samples.tolist(), [0])
                    from core.diagnostics.profiles import logging_plan
                    valid_names = {channel['name'] for channel in
                                   logging_plan([])['system_core']['periodic']
                                   if int(core.get(channel['name'] + '.Quality', raw=True).samples[0]) & 1}
                    self.assertEqual(len(valid_names), 29)
                    self.assertIn('System.Node.0.RamUsed', valid_names)
                    self.assertIn('System.Storage.State', valid_names)
                    self.assertTrue(all(f'System.Can.{bus}.{field}' in valid_names
                                        for bus in range(4)
                                        for field in ('Rx', 'Tx', 'Errors', 'Drops', 'State')))
                with MDF(capture / 'calibration-events.mf4') as calibration:
                    events = calibration.get('System.Event.RecordV1', raw=True).samples
                    self.assertEqual(len(events), 1)
                    from core.diagnostics.events import RECORD
                    self.assertEqual(RECORD.unpack(bytes(events[0]))[5], before['generation'])
                after = process.core_counters()
                self.assertEqual(after['boot'], process.boot)
                self.assertEqual(after['generation'], 0)
                self.assertEqual(after['can_rx'], (3, 0, 0, 0))
                snapshot = process.core_snapshot()
                self.assertEqual(snapshot['can_rx'], (3, 0, 0, 0))
                self.assertGreater(snapshot['can_rx_last_ns'][0], 0)
                self.assertGreaterEqual(snapshot['source_time_ns'], snapshot['can_rx_last_ns'][0])
                self.assertGreater(snapshot['core_releases'][0], before_snapshot['core_releases'][0])
                self.assertLessEqual(snapshot['core_misses'][0], snapshot['core_releases'][0])
                raw_snapshot = process.request('core-snapshot 1').split()
                raw_snapshot[6] = '00' * 16
                with patch.object(process, 'request', return_value=' '.join(raw_snapshot)):
                    with self.assertRaisesRegex(RuntimeError, 'boot mismatch'):
                        process.core_snapshot()
                raw_snapshot = process.request('core-snapshot 1').split()
                raw_snapshot[8] = '2'
                with patch.object(process, 'request', return_value=' '.join(raw_snapshot)):
                    with self.assertRaisesRegex(RuntimeError, 'publication generation mismatch'):
                        process.core_snapshot()
                raw_snapshot = process.request('core-snapshot 1').split()
                raw_snapshot[34] = '-1'
                with patch.object(process, 'request', return_value=' '.join(raw_snapshot)):
                    with self.assertRaisesRegex(RuntimeError, 'failed validation'):
                        process.core_snapshot()
                from services.mdf.native_core import sample_runtime_core
                samples = {sample.name: sample for sample in sample_runtime_core(
                    snapshot['source_time_ns'], process, expected_owner=(process.boot, 0))}
                self.assertEqual((samples['System.Can.0.Rx'].value,
                                  samples['System.Can.0.Rx'].quality), (3, 1))
                self.assertIn(samples['System.Can.0.Rx'].source_ns, (snapshot['can_rx_last_ns'][0],))
                self.assertEqual(samples['System.Node.0.CpuBusy'].quality, 0)
                self.assertEqual(samples['System.Node.0.State'].value, 3)
                valid_names = {name for name, sample in samples.items() if sample.quality & 1}
                self.assertEqual(valid_names, {
                    'System.Node.0.State', 'System.Core.0.DeadlineMiss',
                    *(f'System.Can.{bus}.Rx' for bus in range(4))})
                with self.assertRaisesRegex(RuntimeError, 'changed owner'):
                    sample_runtime_core(process.sample_time, process,
                                        expected_owner=(process.boot, 1))

    def test_autonomous_core_acquisition_uses_monotonic_deadlines(self):
        from engineering.sysadmin.project_process import open_local_project
        from services.mdf.native_core import LinuxNodeMetrics
        from services.mdf.native_session import NativeSession

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'authored'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_text())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()), message='Intel',
                        signal='Value', period_ns=20_000_000)
            project.write_text(json.dumps(spec))
            bundle = build(project)
            with open_local_project(bundle['manifest'], autonomous=True) as (process, dataset):
                handle = process.catalog.handle(next(
                    row['object_id'] for row in json.loads(process.catalog.export())['objects']
                    if row['name'] == 'App.Output'))
                task, _ = process.capture_task_for((handle,))
                from engineering.cli.__main__ import HostClient
                provider_host = object.__new__(HostClient)
                provider_host.bank = process
                provider_host.tick = process.sample_time
                provider_host.sil_transport = None
                provider_host.sil_tx_counts = [0] * 4
                recording = NativeSession(
                    root / 'autonomous-core', native_writer_path(
                        'VCLP_NATIVE_PROFILE_B_WRITER', 'vclp-native-dp-b'),
                    process, (handle,), dataset, process.boot, 0, process.sample_time,
                    profile='A', authored_task=task, block_count=4,
                    linux_metrics=LinuxNodeMetrics(),
                    provider_observations=provider_host.core_provider_observations)
                recording.sample_core(process.sample_time)
                first_source = recording.core_clock_origin_monotonic_ns
                sleep(1.05)
                recording.sample_core(process.sample_time)
                self.assertEqual(recording.core.samples, 2)
                self.assertGreater(recording.core_next_acquisition_monotonic_ns,
                                   first_source + 1_000_000_000)
                sleep(2.1)
                recording.sample_core(process.sample_time)
                self.assertEqual(recording.core.samples, 3)
                self.assertGreaterEqual(recording.core_missed_intervals, 1)
                status = recording.close(now_ns=process.sample_time)
                self.assertEqual(status['status'], 'INCOMPLETE', status)
                self.assertGreaterEqual(status['system_core_missed_intervals'], 1)
                self.assertEqual(recording.core.missed_intervals, 0)
                self.assertGreater(status['committed_segments'], 0)
                from asammdf import MDF
                with MDF(root / 'autonomous-core' / 'system-core.mf4') as core:
                    capture_ns = list(map(int, core.get('CaptureNs', raw=True).samples))
                    self.assertEqual(len(capture_ns), 3)
                    self.assertGreaterEqual(capture_ns[1] - capture_ns[0], 1_000_000_000)
                    self.assertGreaterEqual(capture_ns[2] - capture_ns[1], 2_000_000_000)
                    self.assertEqual(core.get('System.Time.0.State', raw=True).samples.tolist(), [0, 0, 0])
                    self.assertEqual(core.get('System.Time.0.State.Quality', raw=True).samples.tolist(), [1, 1, 1])
                    self.assertEqual(core.get('System.Node.0.CpuBusy.Quality', raw=True).samples.tolist(), [0, 1, 1])
                    self.assertEqual(core.get('System.Node.0.RamUsed.Quality', raw=True).samples.tolist(), [1, 1, 1])
                    from core.diagnostics.profiles import logging_plan
                    valid_names = {channel['name'] for channel in
                                   logging_plan([])['system_core']['periodic']
                                   if int(core.get(channel['name'] + '.Quality', raw=True).samples[-1]) & 1}
                    self.assertEqual(len(valid_names), 15)
                with MDF(root / 'autonomous-core' / 'system-events.mf4') as events:
                    from core.diagnostics.events import RECORD
                    rows = [RECORD.unpack(bytes(value)) for value in
                            events.get('System.Event.RecordV1', raw=True).samples]
                    gaps = [row for row in rows if row[2] == 19]
                    self.assertEqual(len(gaps), 1)
                    self.assertEqual(gaps[0][13], status['system_core_missed_intervals'])
                    self.assertEqual(gaps[0][9], bytes.fromhex(process.boot))

    def test_native_paced_run_delivers_commits_without_sample_responses(self):
        from engineering.sysadmin.project_process import open_local_project

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'authored'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_bytes())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()), message='Intel',
                        signal='Value', period_ns=20_000_000, log_interval_ns=20_000_000)
            project.write_text(json.dumps(spec))
            bundle = build(project)
            with open_local_project(bundle['manifest']) as (process, dataset):
                output_id = next(row['object_id'] for row in json.loads(process.catalog.export())['objects']
                                 if row['name'] == 'App.Output')
                task, selected = process.capture_task_for((process.catalog.handle(output_id),))
                fifo = root / 'paced-capture.fifo'
                os.mkfifo(fifo, 0o600)
                reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
                try:
                    process.capture_start(task, fifo, selected, dataset.identity, 8)
                    result = process.run_paced(60_000_000)
                    accepted, lost, _, _ = process.capture_status(task, stop=True)
                    raw = bytearray()
                    while True:
                        try:
                            chunk = os.read(reader, 4096)
                        except BlockingIOError:
                            break
                        if not chunk:
                            break
                        raw.extend(chunk)
                finally:
                    os.close(reader)
            self.assertEqual(result['releases'], 3)
            self.assertEqual(result['deadline_misses'], 0)
            self.assertGreaterEqual(result['elapsed_ns'], 60_000_000)
            self.assertEqual((accepted, lost, len(raw)), (3, 0, 3 * 70))

    def test_authored_task_capture_uses_native_commit_blocks(self):
        from struct import unpack_from
        from engineering.sysadmin.project_process import open_local_project

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'authored'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_bytes())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()), message='Intel',
                        signal='Value', gain=2, period_ns=20_000_000, log_interval_ns=40_000_000)
            project.write_text(json.dumps(spec))
            bundle = build(project)
            with open_local_project(bundle['manifest']) as (process, dataset):
                output_id = next(row['object_id'] for row in json.loads(process.catalog.export())['objects']
                                 if row['name'] == 'App.Output')
                task, selected = process.capture_task_for((process.catalog.handle(output_id),))
                fifo = root / 'authored-capture.fifo'
                os.mkfifo(fifo, 0o600)
                reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
                try:
                    process.capture_start(task, fifo, selected, dataset.identity, 4)
                    observations = [process.frame(bytes.fromhex(value)) for value in (
                        '0204000000000000', '0208000000000000', '020c000000000000')]
                    status = process.capture_status_details(task, stop=True)
                    deadline = monotonic() + 3.5
                    while not status['drained'] and monotonic() < deadline:
                        sleep(0.001)
                        status = process.capture_status_details(task)
                    accepted, lost = status['accepted'], status['lost']
                    high_water, pool_bytes = status['high_water'], status['pool_bytes']
                    self.assertTrue(status['drained'], status)
                    self.assertFalse(status['failed'], status)
                    raw = bytearray()
                    while True:
                        try:
                            chunk = os.read(reader, 1024 * 1024)
                        except BlockingIOError:
                            break
                        if not chunk:
                            break
                        raw.extend(chunk)
                finally:
                    os.close(reader)
            self.assertEqual((accepted, lost), (3, 0))
            self.assertGreaterEqual(high_water, 1)
            self.assertEqual(pool_bytes, 4 * 70)
            self.assertEqual(len(raw), 3 * 70)
            rows = [raw[offset:offset + 70] for offset in range(0, len(raw), 70)]
            self.assertEqual([unpack_from('<Q', row, 8)[0] for row in rows],
                             [item.dispatch_ns for item in observations])
            self.assertEqual([unpack_from('<Q', row, 32)[0] for row in rows], [1, 2, 3])
            self.assertEqual([unpack_from('<Q', row, 60)[0] for row in rows],
                             [item.bits for item in observations])
            self.assertTrue(all(row[68] & 1 for row in rows))
            if writer := os.environ.get('VCLP_NATIVE_PROFILE_B_WRITER'):
                layout = root / 'authored-profile-a.tsv'
                layout.write_text(
                    'f\t8\ttime\nu\t8\tCaptureNs\nu\t8\tDispatchNs\nu\t8\tSourceNs\n'
                    'u\t8\tCommit\nu\t8\tRelease\nu\t4\tSourceSeq\nu\t4\tLostBefore\n'
                    'u\t4\tRevisionRef\nf\t8\tApp.Output\nu\t1\tApp.Output.Quality\n'
                    'u\t1\tApp.Output.Local\n')
                recording = root / 'authored.mf4'
                result = subprocess.run([writer, str(recording), str(layout)], input=raw,
                                        capture_output=True, check=False, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
                mdf = Mdf(str(recording), convert_after_read=False)
                for name, expected in (
                        ('Commit', [1, 2, 3]),
                        ('CaptureNs', [item.dispatch_ns for item in observations]),
                        ('App.Output', [unpack_from('<d', row, 60)[0] for row in rows]),
                        ('App.Output.Quality', [row[68] for row in rows])):
                    self.assertEqual(list(mdf.get_channel_data(name)), expected, name)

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
                    evidence = client.call('deploy-validate', manifest=candidate.read_text())['validation']
                    self.assertEqual(evidence['manifest_sha256'], sha256(candidate.read_bytes()).hexdigest())
                    self.assertEqual(client.call('deploy-status')['state'], 'IDLE')

    def test_variable_classic_and_fd_all_buses_and_mdf(self):
        from struct import unpack

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_bytes())
            fd_id = 0x18DAF110
            (source / 'formats.dbc').write_text(
                f'BO_ {fd_id | 0x80000000} FD: 12 ECU\n'
                ' SG_ A : 64|8@1+ (1,0) [0|255] "" ECU\n'
                ' SG_ B : 72|8@1+ (1,0) [0|255] "" ECU\n'
                'BO_ 802 Short: 2 ECU\n'
                ' SG_ Value : 0|16@1+ (1,0) [0|65535] "" ECU\n'
                'BO_ 803 Long: 64 ECU\n'
                ' SG_ Last : 504|8@1+ (1,0) [0|255] "" ECU\n')
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()), message='Intel', signal='Value',
                        period_ns=40_000_000, log_interval_ns=40_000_000,
                        rx_profile={'signal_limit': 6, 'max_age_ns': 40_000_000, 'invalidate_stale': True},
                        extra_rx=[{'dbc': str(Path('tests/runtime/dbc/bus1.dbc').resolve()),
                                   'bus': 1, 'message': 'Motorola', 'signal': 'Value'},
                                  {'dbc': 'formats.dbc', 'bus': 2, 'message': 'FD', 'signal': 'A'},
                                  {'dbc': 'formats.dbc', 'bus': 2, 'message': 'FD', 'signal': 'B'},
                                  {'dbc': 'formats.dbc', 'bus': 3, 'message': 'Short', 'signal': 'Value'},
                                  {'dbc': 'formats.dbc', 'bus': 2, 'message': 'Long', 'signal': 'Last'}])
            project.write_text(json.dumps(spec))
            bundle = build(project)
            keys = {'operator': 'local-project-operator-key', 'reader': 'local-project-reader-test'}
            credentials = root / 'keys.json'
            credentials.write_text(json.dumps(keys))
            rx = {'id': 801, 'dlc': 8, 'flags': 0}
            with self.owner(root, credentials, bundle, variable_rx=True) as device:
                with Client(device['endpoint']) as client:
                    client.hello(device, keys['operator'])
                    objects = {row['name']: row['object_id'] for row in client.call('catalog')}

                    def sample(name, predicate):
                        until = monotonic() + 4
                        while monotonic() < until:
                            for result in client.call('measure', object_id=objects[name])['samples']:
                                number = unpack('<d', result['bits'].to_bytes(8, 'little'))[0]
                                if predicate(result, number):
                                    return result
                            sleep(.01)
                        self.fail(f'No matching native observation for {name}')

                    names = ('CAN.Input', 'CAN.Input2', 'CAN.Input3', 'CAN.Input4', 'CAN.Input5', 'CAN.Input6', 'App.Output')
                    for name in names:
                        client.call('subscribe', object_id=objects[name])
                    with Client(device['endpoint']) as reader:
                        reader.hello(device, keys['reader'])
                        with self.assertRaises(RemoteError):
                            reader.call('can-frame', bus=0, payload='0214000000000000', **rx)
                    with self.assertRaisesRegex(RemoteError, 'outside'):
                        client.call('can-frame', bus=4, payload='0214000000000000', **rx)
                    sample('CAN.Input2', lambda row, _: row['quality'] == 0)
                    client.call('record-start', name='variable')
                    self.assertTrue(client.call('can-frame', bus=0, id=900, dlc=1, flags=0,
                                                payload='ab')['accepted'])
                    self.assertTrue(client.call('can-frame', bus=1, payload='0000fff000000000', **rx)['accepted'])
                    fresh = sample('CAN.Input2', lambda row, value: row['quality'] == 1 and value == -2)
                    stale = sample('CAN.Input2', lambda row, value: row['quality'] == 2 and value == -2)
                    self.assertEqual(stale['source_ns'], fresh['source_ns'])
                    self.assertGreater(stale['dispatch_ns'] - stale['source_ns'], 40_000_000)
                    fd_payload = '00010203040506072a4d0a0b'
                    self.assertTrue(client.call('can-frame', bus=2, id=fd_id, dlc=9, flags=13,
                                                payload=fd_payload)['accepted'])
                    first = sample('CAN.Input3', lambda row, value: row['quality'] == 1 and value == 42)
                    second = sample('CAN.Input4', lambda row, value: row['quality'] & 1 and value == 77)
                    self.assertEqual((first['source_ns'], first['source_seq']),
                                     (second['source_ns'], second['source_seq']))
                    self.assertTrue(client.call('can-frame', bus=3, id=802, dlc=2, flags=0,
                                                payload='3412')['accepted'])
                    sample('CAN.Input5', lambda row, value: row['quality'] & 1 and value == 0x1234)
                    long_payload = bytes(range(64))
                    self.assertTrue(client.call('can-frame', bus=2, id=803, dlc=15, flags=4,
                                                payload=long_payload.hex())['accepted'])
                    sample('CAN.Input6', lambda row, value: row['quality'] & 1 and value == 63)
                    sample('App.Output', lambda row, value: row['quality'] == 2 and value == 2)
                    received = client.call('can-frame', bus=0, payload='0214000000000000', **rx)
                    self.assertTrue(received['accepted'])
                    recovered = sample('CAN.Input', lambda row, value: row['quality'] == 1 and value == 6)
                    self.assertEqual(recovered['source_ns'], received['rx_ns'])
                    self.assertGreater(recovered['dispatch_ns'], recovered['source_ns'])
                    sample('App.Output', lambda row, value: row['quality'] == 1 and value == 6)
                    stop = client.call('record-stop')
                    self.assertEqual(stop['status'], 'COMPLETE', stop)
                    session, = client.call('session-list')
                    download(client, session, root / 'download')

            observed = {}
            quality = {}
            core_observed = {}
            core_quality = {}
            payloads = set()
            for segment in (root / 'download').glob('*.mf4'):
                data = Mdf(str(segment), convert_after_read=False)
                for name in ('System.Can.0.Rx', 'System.Node.0.CpuBusy'):
                    if name in data:
                        core_observed.setdefault(name, set()).update(data.get_channel_data(name))
                        core_quality.setdefault(name, set()).update(data.get_channel_data(f'{name}.Quality'))
                for name in names:
                    if name in data:
                        observed.setdefault(name, set()).update(data.get_channel_data(name))
                        quality.setdefault(name, set()).update(zip(data.get_channel_data(name),
                                                                    data.get_channel_data(f'{name}.Quality')))
                if 'CAN_DataFrame.DataBytes' in data:
                    fields = ('BusChannel', 'ID', 'IDE', 'EDL', 'BRS', 'DLC', 'DataLength', 'DataBytes')
                    channels = [data.get_channel_data(f'CAN_DataFrame.{key}') for key in fields]
                    payloads.update((*map(int, metadata), bytes(payload)[:int(metadata[-1])])
                                    for *metadata, payload in zip(*channels))
            self.assertTrue(core_observed['System.Can.0.Rx'])
            self.assertTrue(core_observed['System.Can.0.Rx'])
            self.assertEqual(core_quality['System.Can.0.Rx'], {1})
            self.assertEqual(core_quality['System.Node.0.CpuBusy'], {0})
            self.assertIn(6, observed['CAN.Input'])
            self.assertIn(-2, observed['CAN.Input2'])
            self.assertIn(6, observed['App.Output'])
            self.assertIn(42, observed['CAN.Input3'])
            self.assertIn(77, observed['CAN.Input4'])
            self.assertIn(0x1234, observed['CAN.Input5'])
            self.assertIn(63, observed['CAN.Input6'])
            for name in ('CAN.Input', 'App.Output'):
                self.assertTrue({(2, 2), (6, 1)} <= quality[name], quality[name])
            self.assertTrue({(0, 0), (-2, 2)} <= quality['CAN.Input2'], quality['CAN.Input2'])
            self.assertEqual(payloads, {
                (0, 900, 0, 0, 0, 1, 1, b'\xab'),
                (0, 801, 0, 0, 0, 8, 8, bytes.fromhex('0214000000000000')),
                (1, 801, 0, 0, 0, 8, 8, bytes.fromhex('0000fff000000000')),
                (2, fd_id, 1, 1, 1, 9, 12, bytes.fromhex(fd_payload)),
                (3, 802, 0, 0, 0, 2, 2, bytes.fromhex('3412')),
                (2, 803, 0, 1, 0, 15, 64, long_payload),
            })
            standalone = root / 'device' / 'recordings' / 'standalone'
            with self.owner(root, credentials, bundle, recording='standalone'):
                # The device starts and advances capture without an Engineering session.
                deadline = monotonic() + 4
                while len(tuple(standalone.glob('*.mf4'))) < 3 and monotonic() < deadline:
                    sleep(.02)
                self.assertGreaterEqual(len(tuple(standalone.glob('*.mf4'))), 3)
            status = json.loads((standalone / 'capture_status.json').read_bytes())
            self.assertEqual(status['status'], 'COMPLETE', status)
            values = set()
            for segment in standalone.glob('*.mf4'):
                data = Mdf(str(segment), convert_after_read=False)
                if 'App.Output' in data:
                    values.update(data.get_channel_data('App.Output'))
            self.assertEqual(values, {2})

    def test_ingress_and_raw_capture_between_releases_at_two_periods(self):
        from engineering.network.project_host import open_project_device
        from engineering.sysadmin.project_process import open_local_project

        for period in (20_000_000, 100_000_000):
            with self.subTest(period=period), TemporaryDirectory() as folder:
                root = Path(folder)
                source = root / 'source'
                source.mkdir()
                project = create(source)
                config = json.loads(project.read_bytes())
                config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                              message='Intel', signal='Value',
                              period_ns=period, log_interval_ns=period)
                project.write_text(json.dumps(config))
                bundle = build(project)
                with open_local_project(bundle['manifest']) as (process, _):
                    output, (missing,) = process.sample(0, 0, None)
                    self.assertEqual((output.quality, missing.quality, missing.source_ns), (0, 0, 0))
                capture = root / 'capture'
                with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                         bytes.fromhex('0204000000000000'), variable_rx=True) as host:
                    host.call('record-start', {'path': str(capture)}, engineering=host.engineering)
                    stamps = []
                    for group in range(2):
                        release = host.tick
                        for index in range(24):
                            stamp = release + (index + 1) * 1000
                            frame = {'bus': 0, 'id': 801, 'dlc': 8, 'flags': 0,
                                     'payload': bytes([2, index, 0, 0, 0, 0, 0, 0]).hex()}
                            acknowledgment = host.call('can-frame', frame, now=stamp, engineering=host.engineering)
                            self.assertEqual(acknowledgment['rx_ns'], stamp)
                            stamps.append(stamp)
                        self.assertEqual(host.tick, release)
                        self.assertEqual(host.call('frame', {}), group + 2)
                        self.assertEqual(host.last_samples[1].source_ns, stamps[-1])
                    outcome = host.stop_recording()
                    self.assertEqual(outcome['status'], 'COMPLETE', outcome)
                recorded = []
                for segment in sorted(capture.glob('*.mf4')):
                    data = Mdf(str(segment), convert_after_read=False)
                    if 'CAN_DataFrame.SourceNs' in data:
                        recorded.extend(map(int, data.get_channel_data('CAN_DataFrame.SourceNs')))
                self.assertEqual(recorded, stamps)

    def test_three_native_applications_exchange_commits_at_distinct_periods(self):
        from struct import unpack

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source'
            source.mkdir()
            project = create(source)
            for name, input_token, output_token, expression in (
                    ('fast', 'OUTPUT', 'AUX_1', 'number * 10'),
                    ('slow', 'AUX_1', 'AUX_2', 'number + 3')):
                (source / f'{name}.c').write_text(f"""
#include "vclp_abi.h"
#include "project_tokens.h"
#include <string.h>
static vclp_status_t lifecycle(vclp_ctx_t* ctx) {{
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_FAULT;
}}
static vclp_status_t step(vclp_ctx_t* ctx) {{
    static uint32_t sequence;
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t input = {{0}}, value = {{0}};
    double number;
    if (api->read(ctx, PROJECT_{input_token}, &input) != VCLP_OK) return VCLP_STALE;
    memcpy(&number, &input.bits, sizeof(number));
    number = {expression};
    memcpy(&value.bits, &number, sizeof(number));
    value.source_ns = api->now_ns(ctx);
    value.source_seq = ++sequence;
    value.generation = 1;
    value.quality = input.quality;
    value.type = 10;
    return api->publish(ctx, PROJECT_{output_token}, &value);
}}
static const vclp_task_entry_t task[] = {{{{PROJECT_TASK_ID, step}}}};
static const vclp_app_desc_v1_t descriptor = {{
    sizeof(vclp_app_desc_v1_t), 1, 1, {{PROJECT_TASK_ID}}, 1, task,
    lifecycle, lifecycle, lifecycle, lifecycle
}};
const vclp_app_desc_v1_t* vclp_get_app_v1(void) {{ return &descriptor; }}
""")
            config = json.loads(project.read_bytes())
            config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                          message='Intel', signal='Value', period_ns=40_000_000, log_interval_ns=40_000_000,
                          applications=[
                              {'source': 'fast.c', 'core': 1, 'period_ns': 80_000_000,
                               'execution_budget_ns': 10_000, 'inputs': ['OUTPUT'], 'output': 'Chain.Fast'},
                              {'source': 'slow.c', 'core': 2, 'period_ns': 120_000_000,
                               'execution_budget_ns': 10_000, 'inputs': ['AUX_1'], 'output': 'Chain.Slow'},
                          ])
            rejection = config | {'applications': [config['applications'][0] | {
                'core': 0, 'execution_budget_ns': 80_000_000}]}
            project.write_text(json.dumps(rejection))
            with self.assertRaisesRegex(ValueError, 'CPU_BUDGET'):
                build(project)
            project.write_text(json.dumps(config))
            bundle = build(project, host_build_profile='release')
            build_info = bundle['host_build']
            self.assertEqual(build_info['profile'], 'release')
            self.assertEqual(build_info['optimization_flags'], ['-O2'])
            self.assertEqual(len(build_info['commands']), 4)
            self.assertTrue(all('-O2' in command for command in build_info['commands']))
            self.assertTrue(all('-O0' not in command for command in build_info['commands']))
            self.assertIn('c++', build_info['compiler_identities'])
            self.assertEqual(build_info['executable_sha256'],
                             sha256(Path(bundle['executable']).read_bytes()).hexdigest())
            keys = {'operator': 'local-project-operator-key', 'reader': 'local-project-reader-test'}
            credentials = root / 'keys.json'
            credentials.write_text(json.dumps(keys))
            with self.owner(root, credentials, bundle) as device, Client(device['endpoint']) as client:
                client.hello(device, keys['operator'])
                objects = {row['name']: row['object_id'] for row in client.call('catalog')}
                channels = ('App.Output', 'Chain.Fast', 'Chain.Slow')
                for name in channels:
                    client.call('subscribe', object_id=objects[name])
                client.call('record-start', name='multi')

                def consecutive(name, value):
                    rows = []
                    deadline = monotonic() + 4
                    while monotonic() < deadline:
                        for item in client.call('measure', object_id=objects[name])['samples']:
                            number = unpack('<d', item['bits'].to_bytes(8, 'little'))[0]
                            if number == value:
                                rows.append(item)
                        if len(rows) >= 2:
                            return rows[:2]
                        sleep(.01)
                    self.fail(f'Missing native application observations for {name}')

                for name, value, task, core, period in zip(
                        channels, (2, 20, 23), (9, 10, 11), (0, 1, 2), (40, 80, 120)):
                    left, right = consecutive(name, value)
                    self.assertEqual((left['task'], left['core'], left['generation']), (task, core, 1))
                    self.assertEqual(right['dispatch_ns'] - left['dispatch_ns'], period * 1_000_000)

                tx = str(uuid4())
                base = client.call('status')['active_revision']
                client.call('scalar', tx=tx, base=base, object=objects['App.Gain'], value=3)
                client.call('prepare', tx=tx)
                client.call('activate', tx=tx)
                active = client.call('status')['active_revision']
                self.assertNotEqual(base, active)
                consecutive('Chain.Slow', 63)
                report = client.call('record-stop')
                self.assertEqual(report['status'], 'COMPLETE', report)
                session, = client.call('session-list')
                download(client, session, root / 'download')

            observed = {name: set() for name in channels}
            revisions = {}
            for segment in (root / 'download').glob('*.mf4'):
                data = Mdf(str(segment), convert_after_read=False)
                for name in channels:
                    if name in data:
                        observed[name].update(data.get_channel_data(name))
                if 'App.Output.ParameterRevisionPresent' in data:
                    parts = [data.get_channel_data(f'App.Output.ParameterRevision{offset}')
                             for offset in range(0, 32, 8)]
                    for number, present, *words in zip(data.get_channel_data('App.Output'),
                                                      data.get_channel_data('App.Output.ParameterRevisionPresent'),
                                                      *parts):
                        if present:
                            revision = b''.join(int(word).to_bytes(8, 'big') for word in words).hex()
                            revisions.setdefault(number, set()).add(revision)
            for name, before, after in zip(channels, (2, 20, 23), (6, 60, 63)):
                self.assertTrue({before, after} <= observed[name], observed)
            self.assertEqual(revisions[2], {base})
            self.assertEqual(revisions[6], {active})

    def test_authored_boolean_trigger_retains_full_logical_window(self):
        from engineering.network.project_host import open_project_device
        from services.session.library import open_session

        second = 1_000_000_000
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source'
            source.mkdir()
            project = create(source)
            (source / 'trigger.c').write_text("""
#include "vclp_abi.h"
#include "project_tokens.h"
#include <string.h>
static vclp_status_t lifecycle(vclp_ctx_t* ctx) {
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_FAULT;
}
static vclp_status_t step(vclp_ctx_t* ctx) {
    static uint32_t sequence;
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t input = {0}, output = {0};
    double number;
    if (api->read(ctx, PROJECT_OUTPUT, &input) != VCLP_OK) return VCLP_STALE;
    memcpy(&number, &input.bits, sizeof(number));
    output.bits = number > 4;
    output.source_ns = api->now_ns(ctx);
    output.source_seq = ++sequence;
    output.generation = 1;
    output.quality = input.quality;
    output.type = 11;
    return api->publish(ctx, PROJECT_AUX_1, &output);
}
static const vclp_task_entry_t task[] = {{PROJECT_TASK_ID, step}};
static const vclp_app_desc_v1_t descriptor = {
    sizeof(vclp_app_desc_v1_t), 1, 1, {12}, 1, task,
    lifecycle, lifecycle, lifecycle, lifecycle
};
const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &descriptor; }
""")
            config = json.loads(project.read_bytes())
            config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                          message='Intel', signal='Value', period_ns=second, log_interval_ns=second,
                          applications=[{'source': 'trigger.c', 'core': 1, 'period_ns': second,
                                         'execution_budget_ns': 10_000, 'inputs': ['OUTPUT'],
                                         'output': 'Trigger.Active', 'output_type': 'bool'}])
            retention = {'bytes': 192 * 256 * 1024, 'bytes_per_second': 256 * 1024, 'event_slots': 1}
            config['operation'] = {'initial_dataset': 'bundle', 'auto_record': {
                'prefix': 'vehicle', 'retention': retention,
                'trigger_rules': [{'id': 'level', 'condition': 'AUX_1', 'mode': 'rising',
                                   'debounce_ns': 0, 'holdoff_ns': second}],
            }}
            project.write_text(json.dumps(config))
            bundle = build(project)
            capture = root / 'triggered'
            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000'), variable_rx=True) as host:
                operation = host.bank.configuration['operation']['auto_record']
                self.assertEqual(operation['retention'], config['operation']['auto_record']['retention'])
                host.call('record-start', {'path': str(capture), 'retention': operation['retention'],
                                           'trigger_rules': operation['trigger_rules']})
                for release in range(2, 128):
                    payload = '0214000000000000' if 61 <= release < 64 or release >= 66 else '0204000000000000'
                    frame = {'bus': 0, 'id': 801, 'dlc': 8, 'flags': 0, 'payload': payload}
                    host.call('can-frame', frame, now=release * second - 1, engineering=host.engineering)
                    host.call('frame', {})
                    host.writer.queue.join()
                    if release == 63:
                        host.call('record-trigger', {'event': 'overbooked'})
                        host.writer.queue.join()
                        self.assertEqual(host.call('record-status', {})['last_retention_operation']['status'],
                                         'REJECTED')
                outcome = host.stop_recording()
                self.assertEqual(outcome['status'], 'COMPLETE', outcome)
            session = open_session(capture)
            self.assertEqual(session.metadata['context']['deployment_id'], read_manifest(bundle['manifest'])[1].identity)
            retained = session.metadata['retention']['events']['level-1']
            self.assertEqual(retained['triggers_ns'], [61 * second, 66 * second])
            self.assertEqual((retained['start_ns'], retained['end_ns']), (second, 126 * second))
            self.assertEqual(retained['status'], 'AVAILABLE')
            by_name = {segment['name']: segment for segment in session.manifest['segments']}
            observed = []
            for name in retained['segments']:
                data = Mdf(str(session.segment(by_name[name])), convert_after_read=False)
                if 'Trigger.Active' in data:
                    observed.extend(zip(map(int, data.get_channel_data('Trigger.Active.CaptureNs')),
                                        map(bool, data.get_channel_data('Trigger.Active'))))
            self.assertEqual(observed, [(index * second, 61 <= index < 64 or index >= 66) for index in range(1, 127)])

            early = root / 'early'
            with open_project_device(bundle['manifest'], root / 'early-journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000'), variable_rx=True) as host:
                host.call('record-start', {'path': str(early), 'retention': retention})
                host.call('frame', {})
                host.call('record-trigger', {'event': 'early'})
                host.writer.queue.join()
                self.assertEqual(host.stop_recording()['status'], 'INCOMPLETE')
            self.assertEqual(open_session(early).metadata['retention']['events']['early']['status'], 'COLLECTING')

            # The deployed profile starts capture on each actual owner boot.
            # No client is needed to start or finalize it.
            keys = {'operator': 'local-project-operator-key', 'reader': 'local-project-reader-test'}
            credentials = root / 'keys.json'
            credentials.write_text(json.dumps(keys))
            with self.owner(root, credentials, bundle) as first:
                pass
            with self.owner(root, credentials, bundle) as second_boot:
                self.assertNotEqual(first['boot'], second_boot['boot'])
                with Client(second_boot['endpoint']) as client:
                    client.hello(second_boot, keys['reader'])
                    self.assertEqual(client.call('record-status')['status'], 'OPEN')
            sessions = sorted((root / 'device/recordings').glob('vehicle-*'))
            self.assertEqual(len(sessions), 2)
            for path in sessions:
                recording = open_session(path)
                self.assertEqual(recording.status, 'COMPLETE')
                self.assertEqual(recording.metadata['context']['retention_profile'], retention)
                self.assertEqual(recording.metadata['context']['trigger_rules'], operation['trigger_rules'])

    def test_native_retention_protects_multiple_streams_and_active_reader_pin(self):
        from base64 import b64decode
        from services.session.library import open_session
        from services.session.transfer import transfer

        second = 1_000_000_000
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'authored'
            source.mkdir()
            project = create(source)
            spec = json.loads(project.read_text())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value', period_ns=second, log_interval_ns=second)
            project.write_text(json.dumps(spec))
            bundle = build(project)
            capture = root / 'native-retention'
            retention = {'bytes': 64 * 1024 * 1024, 'bytes_per_second': 256 * 1024,
                         'event_slots': 2}
            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000'),
                                     native_writer=native_writer_path(
                                         'VCLP_NATIVE_PROFILE_B_WRITER', 'vclp-native-dp-b'),
                                     native_can_writer=native_writer_path(
                                         'VCLP_NATIVE_CAN_WRITER', 'vclp-native-dp-can')) as host:
                object_id = next(identity for identity in host.native_sources
                                 if host.bank.catalog.resolve(host.bank.catalog.handle(identity))['name'] ==
                                 'App.Output')
                table = {'schema': 1, 'generation': 31,
                         'selections': [{'object_id': object_id, 'mode': 'periodic',
                                         'interval_ns': second}]}
                with self.assertRaisesRegex(ValueError, 'aggregate User/Core/event/Raw CAN demand'):
                    host.call('record-start', {
                        'path': str(root / 'overcommitted'), 'backend': 'native',
                        'logging_table': table, 'retention': retention, 'raw_can': True,
                        'raw_can_max_frames_per_second': 3_000}, engineering=host.engineering)
                self.assertIsNone(host.native_recording)
                opened = host.call('record-start', {
                    'path': str(capture), 'backend': 'native', 'logging_table': table,
                    'retention': retention, 'raw_can': True,
                    'raw_can_max_frames_per_second': 1_000,
                    'can_segment_rows': 8}, engineering=host.engineering)
                self.assertEqual(opened['backend'], 'native')
                child = host.call('record-add-group', {
                    'group': 1, 'objects': [object_id], 'profile': 'B', 'periodic': True,
                    'interval_ns': 2 * second, 'phase_ns': 0, 'block_count': 4,
                    'segment_rows': 5}, engineering=host.engineering)
                self.assertEqual(child['status'], 'OPEN')
                snapshot = {}
                pinned_file = None
                for release in range(1, 221):
                    host.call('frame', {})
                    host.acquire(host.tick)
                    host.process.receive(0, 801, bytes.fromhex('0204000000000000'), 0, host.tick)
                    if release in (61, 70):
                        reply = host.call('record-trigger', {'event': 'overlap'},
                                          engineering=host.engineering)
                        self.assertEqual(reply['retention'], 'PROTECTED')
                    if release == 130:
                        files = transfer(root, 'session-files', {
                            'name': capture.name, 'identity': opened['session_id'], 'active': True},
                            snapshot, active_writer=host.native_recording)
                        pinned_file = next(item for item in files
                                           if item['name'].startswith('segment_') and item['name'].endswith('.mf4'))
                        chunk = transfer(root, 'session-read', {
                            'name': capture.name, 'identity': opened['session_id'],
                            'artifact': pinned_file['name'], 'sha256': pinned_file['sha256'], 'offset': 0},
                            snapshot)
                        self.assertTrue(b64decode(chunk))
                    if release == 182:
                        protected = host.native_recording.retention.status['events']['overlap']
                        self.assertEqual(protected['status'], 'AVAILABLE', protected)
                        self.assertEqual(protected['available_through_ns'], protected['end_ns'])
                        self.assertEqual(host.call('record-release', {'event': 'overlap'},
                                                   engineering=host.engineering)['status'], 'RELEASED')
                    if release == 170:
                        self.assertTrue((capture / pinned_file['name']).is_file())
                self.assertTrue((capture / pinned_file['name']).is_file())
                transfer(root, 'session-release', {}, snapshot)
                for _ in range(15):
                    host.call('frame', {})
                    host.acquire(host.tick)
                    host.process.receive(0, 801, bytes.fromhex('0204000000000000'), 0, host.tick)
                status = host.call('record-stop', {}, engineering=host.engineering)
                self.assertEqual(status['status'], 'COMPLETE', status)
                self.assertGreater(status['committed_segments'], status['retained_segments'])
                self.assertGreater(status['evicted_segments'], 0)
                self.assertEqual(status['raw_can']['committed_segments'],
                                 (status['raw_can']['records'] + 7) // 8)
                early_path = root / 'native-early-trigger'
                early_open = host.call('record-start', {
                    'path': str(early_path), 'backend': 'native', 'logging_table': table,
                    'retention': retention}, engineering=host.engineering)
                host.call('frame', {})
                host.acquire(host.tick)
                early_trigger = host.call('record-trigger', {'event': 'early'},
                                          engineering=host.engineering)
                self.assertEqual(early_trigger['retention'], 'PROTECTED')
                for _ in range(61):
                    host.call('frame', {})
                    host.acquire(host.tick)
                early_status = host.call('record-stop', {}, engineering=host.engineering)
                self.assertEqual(early_status['status'], 'INCOMPLETE', early_status)
            session = open_session(capture)
            self.assertEqual(session.status, 'COMPLETE', session.scan)
            retention_state = session.manifest['retention']
            self.assertEqual(retention_state['events']['overlap']['status'], 'RELEASED')
            self.assertEqual(len(retention_state['events']['overlap']['triggers_ns']), 2)
            self.assertGreater(retention_state['evicted_segments'], 0)
            streams = {item['stream_id'] for item in session.manifest['retention_segments']}
            self.assertTrue({'user-group:0', 'user-group:1', 'system-core', 'raw-can'} <= streams, streams)
            self.assertTrue(all(isinstance(item.get('sha256'), str)
                                for item in session.manifest['retention_segments']))
            self.assertFalse((capture / pinned_file['name']).exists())
            user_segment = next(item for item in session.manifest['segments']
                                if item['name'].endswith('.mf4'))
            from asammdf import MDF
            with MDF(session.segment(user_segment)) as data:
                self.assertGreater(len(data.get('App.Output', raw=True).samples), 0)
            child_mdf = next(item for item in session.manifest['child_artifacts']
                             if item['name'].endswith('.mf4'))
            with MDF(capture / child_mdf['name']) as data:
                self.assertGreater(len(data.get('App.Output', raw=True).samples), 0)
            core_artifact = next(item for item in session.manifest['mandatory_artifacts']
                                 if item['name'].startswith('system-core') and
                                 item['name'].endswith('.mf4'))
            with MDF(capture / core_artifact['name']) as data:
                self.assertGreater(len(data.get('CaptureNs', raw=True).samples), 0)
            raw_segments = [item for item in session.manifest['retention_segments']
                            if item['stream_id'] == 'raw-can']
            raw_rows = 0
            for item in raw_segments:
                with MDF(capture / item['name']) as data:
                    raw_rows += len(data.get('CAN_DataFrame.ID', raw=True).samples)
            self.assertGreater(raw_rows, 0)
            event_artifacts = [item for item in session.manifest['mandatory_artifacts']
                               if item['name'].startswith('calibration-events/') and
                               item['name'].endswith('.mf4')]
            self.assertTrue(event_artifacts)
            event_rows = 0
            for item in event_artifacts:
                with MDF(capture / item['name']) as data:
                    event_rows += len(data.get('System.Event.RecordV1', raw=True).samples)
            self.assertGreater(event_rows, 0)
            plan = json.loads((capture / 'capture-plan.json').read_bytes())
            for digest in plan['revision_references']:
                self.assertIsInstance(session.dataset(digest), dict)
                self.assertEqual(sha256((capture / f'dataset-{digest}.json').read_bytes()).hexdigest(), digest)
            early_session = open_session(early_path)
            self.assertEqual(early_session.status, 'INCOMPLETE')
            self.assertEqual(early_session.metadata['retention']['events']['early']['status'],
                             'MISSING_PREHISTORY')

    def test_authored_logging_budget_and_scalar_types(self):
        from core.config_compiler.runtime_bindings import SCALAR_CODES

        representations = [
            ('f64', '0x4008000000000000', 3.0),
            ('u64', '0x20000000000001', 9007199254740993),
            ('i64', '0xfffffffffffffffd', -3),
            ('f32', '0x3fc00000', 1.5),
            ('u8', '251', 251), ('i8', '254', -2), ('u16', '65530', 65530), ('i16', '65531', -5),
            ('u32', '4294967290', 4294967290), ('i32', '4294967291', -5), ('bool', '1', 1),
            ('enum32', '4294967293', -3),
            ('f64', '0x4010000000000000', 4.0),
            ('u64', '0x20000000000005', 9007199254740997),
            ('i64', '0xfffffffffffffffa', -6), ('f32', '0x40200000', 2.5),
        ]
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source'
            source.mkdir()
            project = create(source)
            config = json.loads(project.read_bytes())
            config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                          message='Intel', signal='Value', period_ns=100_000_000, log_interval_ns=100_000_000)
            applications, expected = [], {'CAN.Input': 2.0}
            for app in range(4):
                first = 'OUTPUT' if app == 0 else f'AUX_{app}'
                names = ['App.Output' if app == 0 else f'Bank{app}.First',
                         *(f'Bank{app}.Extra{index}' for index in range(1, 4))]
                tokens = [first, *(f'TYPED_{app}_{index}' for index in range(1, 4))]
                samples = representations[4 * app:4 * app + 4]
                extra = [{'token': token, 'name': name, 'kind': kind}
                         for token, name, (kind, _, _) in zip(tokens[1:], names[1:], samples[1:])]
                expected.update({name: value for name, (_, _, value) in zip(names, samples)})
                publications = ''.join(
                    f'value.type = {SCALAR_CODES[kind]}; value.bits = {bits}ULL; '
                    f'if (api->publish(ctx, PROJECT_{token}, &value) != VCLP_OK) return VCLP_FAULT;\n'
                    for token, (kind, bits, _) in zip(tokens, samples))
                task = 'PROJECT_TASK_ID' if app else '9'
                filename = 'app.c' if app == 0 else f'app{app}.c'
                (source / filename).write_text(f"""
#include "vclp_abi.h"
#include "project_tokens.h"
static vclp_status_t lifecycle(vclp_ctx_t* ctx) {{
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_FAULT;
}}
static vclp_status_t step(vclp_ctx_t* ctx) {{
    static uint32_t sequence;
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t value = {{0}};
    value.source_ns = api->now_ns(ctx);
    value.source_seq = ++sequence;
    value.generation = 1;
    value.quality = 1;
    {publications}
    return VCLP_OK;
}}
static const vclp_task_entry_t task[] = {{{{{task}, step}}}};
static const vclp_app_desc_v1_t descriptor = {{
    sizeof(vclp_app_desc_v1_t), 1, 1, {{{task}}}, 1, task,
    lifecycle, lifecycle, lifecycle, lifecycle
}};
const vclp_app_desc_v1_t* vclp_get_app_v1(void) {{ return &descriptor; }}
""")
                if app:
                    applications.append({'source': filename, 'core': app, 'period_ns': 100_000_000,
                                         'execution_budget_ns': 10_000, 'inputs': ['OUTPUT'], 'output': names[0],
                                         'outputs': extra, 'output_type': samples[0][0]})
                else:
                    config['outputs'] = extra
            config['applications'] = applications
            project.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError, 'Logging Table exceeds channel admission'):
                build(project)
            config['log_channel_limit'] = 17
            project.write_text(json.dumps(config))
            bundle = build(project)
            keys = {'operator': 'local-project-operator-key', 'reader': 'local-project-reader-test'}
            credentials = root / 'keys.json'
            credentials.write_text(json.dumps(keys))
            with self.owner(root, credentials, bundle) as device, Client(device['endpoint']) as client:
                client.hello(device, keys['operator'])
                client.call('record-start', name='typed')
                signals = {row['name']: row['object_id'] for row in client.call('catalog')}
                client.call('subscribe', object_id=signals['Bank0.Extra1'])
                deadline = monotonic() + 4
                while not (rows := client.call('measure', object_id=signals['Bank0.Extra1'])['samples']):
                    self.assertLess(monotonic(), deadline)
                    sleep(.01)
                self.assertEqual({row['bits'] for row in rows}, {9007199254740993})
                self.assertEqual(client.call('record-stop')['status'], 'COMPLETE')
                session, = client.call('session-list')
                download(client, session, root / 'download')
            recorded = {key: set() for key in expected}
            for segment in sorted((root / 'download').glob('*.mf4')):
                data = Mdf(str(segment), convert_after_read=False)
                for key in recorded.keys() & data.keys():
                    recorded[key].update(data.get_channel_data(key))
            self.assertEqual(recorded, {key: {value} for key, value in expected.items()})

    def test_authored_structured_calibration_dataset_and_atomic_outputs(self):
        from struct import unpack
        from core.catalog.catalog import Catalog
        from core.datasets.revision import CheckpointHistory, checkpoints_from_events

        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source'
            source.mkdir()
            project = create(source)
            for filename, task, input_name, primary, detail, x, y, iy in (
                    ('app.c', '9', 'INPUT', 'OUTPUT', 'DETAIL', 2, 0, 0),
                    ('secondary.c', 'PROJECT_TASK_ID', 'OUTPUT', 'AUX_1', 'AUX_DETAIL', 1, 1, 1)):
                (source / filename).write_text(f"""
#include "vclp_abi.h"
#include "project_tokens.h"
#include <string.h>
static vclp_status_t lifecycle(vclp_ctx_t* ctx) {{
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_FAULT;
}}
static vclp_status_t step(vclp_ctx_t* ctx) {{
    static uint32_t sequence;
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t input = {{0}}, value = {{0}};
    double signal, lookup, bias, cell, axis;
    if (api->read(ctx, PROJECT_{input_name}, &input) != VCLP_OK ||
        api->param_lookup(ctx, PROJECT_TABLE, {x}, {y}, PROJECT_LOOKUP_INSTANCE, &lookup) != VCLP_OK ||
        api->param_read(ctx, PROJECT_BIAS, &bias, sizeof(bias)) != VCLP_OK ||
        api->param_part(ctx, PROJECT_TABLE, 1, 1, 0, &axis, sizeof(axis)) != VCLP_OK ||
        api->param_part(ctx, PROJECT_TABLE, 3, 0, {iy}, &cell, sizeof(cell)) != VCLP_OK)
        return VCLP_INVALID;
    memcpy(&signal, &input.bits, sizeof(signal));
    signal += lookup + bias;
    memcpy(&value.bits, &signal, sizeof(signal));
    value.source_ns = api->now_ns(ctx);
    value.source_seq = ++sequence;
    value.generation = 1;
    value.quality = input.quality;
    value.type = 10;
    if (api->publish(ctx, PROJECT_{primary}, &value) != VCLP_OK) return VCLP_FAULT;
    cell += axis;
    memcpy(&value.bits, &cell, sizeof(cell));
    return api->publish(ctx, PROJECT_{detail}, &value);
}}
static const vclp_task_entry_t task[] = {{{{{task}, step}}}};
static const vclp_app_desc_v1_t descriptor = {{
    sizeof(vclp_app_desc_v1_t), 1, 2, {{{task}}}, 1, task,
    lifecycle, lifecycle, lifecycle, lifecycle
}};
const vclp_app_desc_v1_t* vclp_get_app_v1(void) {{ return &descriptor; }}
""")
            config = json.loads(project.read_bytes())
            config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                          message='Intel', signal='Value', period_ns=40_000_000, log_interval_ns=40_000_000,
                          active_cell=True,
                          outputs=[{'token': 'DETAIL', 'name': 'App.Detail', 'kind': 'f64'}],
                          streaming={'measurement_slots': 4, 'measurement_cells': 128,
                                     'telemetry_streams': 1, 'telemetry_channels': 1},
                          parameters=[
                              {'token': 'TABLE', 'kind': 'curve', 'initial': {'x': [0, 4], 'values': [0, 4]}},
                              {'token': 'BIAS', 'kind': 'parameter', 'initial': 1},
                          ],
                          applications=[
                              {'source': 'secondary.c', 'core': 1, 'period_ns': 80_000_000,
                               'execution_budget_ns': 10_000, 'inputs': ['OUTPUT'], 'output': 'Chain.Map',
                               'outputs': [{'token': 'AUX_DETAIL', 'name': 'Chain.Detail', 'kind': 'f64'}],
                               'parameters': [
                                  {'token': 'TABLE', 'kind': 'map',
                                   'initial': {'x': [0, 2], 'y': [0, 2], 'values': [[0, 2], [2, 4]]}},
                                  {'token': 'BIAS', 'kind': 'parameter', 'initial': 10},
                               ]},
                          ])
            project.write_text(json.dumps(config))
            bundle = build(project)
            original_executable = sha256(Path(bundle['executable']).read_bytes()).digest()
            keys = {'operator': 'local-project-operator-key', 'reader': 'local-project-reader-test'}
            credentials = root / 'keys.json'
            credentials.write_text(json.dumps(keys))
            with self.owner(root, credentials, bundle) as device, Client(device['endpoint']) as client:
                client.hello(device, keys['operator'])
                objects = {row['name']: row['object_id'] for row in client.call('catalog')}
                channels = ('App.Output', 'App.Detail', 'Chain.Map', 'Chain.Detail')
                for name in channels:
                    client.call('subscribe', object_id=objects[name], depth=32)
                with self.assertRaisesRegex(RemoteError, 'Measurement subscription budget'):
                    client.call('subscribe', object_id=objects['CAN.Input'])
                client.call('record-start', name='structured', record_lookups=True)

                def bank():
                    return client.call('dataset-list')['working']

                def observe(expected, revision):
                    rows = {}
                    until = monotonic() + 4
                    while monotonic() < until:
                        for name, value in zip(channels, expected):
                            for row in client.call('measure', object_id=objects[name])['samples']:
                                number = unpack('<d', row['bits'].to_bytes(8, 'little'))[0]
                                if number == value and row['parameter_revision'] == revision:
                                    rows[name] = row
                        if set(rows) == set(channels):
                            return rows
                        sleep(.01)
                    self.fail(f'Missing expected native values {expected}, observed {rows}')

                def activate(tx):
                    self.assertEqual(client.call('prepare', tx=tx), 'PREPARED')
                    self.assertEqual(client.call('activate', tx=tx), 'APPLIED')
                    return bank()

                def expect_lookup(name, revision, coordinates, cells, weights, result):
                    lookups = client.call('calibration-view', object=objects[name])['lookups']
                    match, = [item for item in lookups if item['revision'] == revision]
                    self.assertEqual((match['x'], match['y']), coordinates)
                    self.assertEqual((match['cells'], match['weights'], match['result']), (cells, weights, result))

                stock = bank()
                client.call('dataset-freeze', name='stock', base=stock)
                rows = observe((5, 4, 17, 4), stock)
                expect_lookup('App.TABLE', stock, (2, 0), [0, 1, 0, 0], [.5, 0], 2)
                expect_lookup('App1.TABLE', stock, (1, 1), [0, 1, 0, 1], [.5, .5], 2)
                self.assertEqual(rows['App.Output']['commit'], rows['App.Detail']['commit'])
                self.assertEqual(rows['Chain.Map']['commit'], rows['Chain.Detail']['commit'])
                with Client(device['endpoint']) as reader:
                    reader.hello(device, keys['reader'])
                    channel = objects['Chain.Map']
                    reader.call('telemetry-attach', objects=[channel])
                    with Client(device['endpoint']) as extra:
                        extra.hello(device, keys['reader'])
                        with self.assertRaisesRegex(RemoteError, 'Telemetry stream budget'):
                            extra.call('telemetry-attach', objects=[objects['App.Output']])
                    until = monotonic() + 4
                    while not reader.call('telemetry-poll')['observations'][channel]['samples']:
                        self.assertLess(monotonic(), until, 'Telemetry did not deliver on its reserved budget')
                        sleep(.01)
                    with self.assertRaises(RemoteError):
                        reader.call('dataset-restore', target='stock', base=stock, tx=str(uuid4()))
                    with self.assertRaises(RemoteError):
                        reader.call('cell', tx=str(uuid4()), base=stock, object=objects['App.TABLE'],
                                    coordinates=[0], value=4)
                tx = str(uuid4())
                client.call('cell', tx=tx, base=stock, object=objects['App.TABLE'], coordinates=[0], value=4)
                curve_revision = activate(tx)
                observe((7, 8, 19, 4), curve_revision)
                with self.assertRaises(RemoteError):
                    client.call('cell', tx=str(uuid4()), base=stock, object=objects['App.TABLE'],
                                coordinates=[0], value=9)
                tx = str(uuid4())
                client.call('cell', tx=tx, base=curve_revision, object=objects['App1.TABLE'],
                            coordinates=[0, 1], value=6)
                map_revision = activate(tx)
                observe((7, 8, 20, 8), map_revision)
                expect_lookup('App1.TABLE', map_revision, (1, 1), [0, 1, 0, 1], [.5, .5], 3)
                self.assertEqual(client.call('parameter', object=objects['App1.BIAS']), 10)
                self.assertEqual(client.call('parameter', object=objects['App.BIAS']), 1)
                client.call('dataset-freeze', name='tuned', base=map_revision)
                compare = client.call('dataset-compare', target='stock', base=map_revision)
                self.assertEqual(set(compare['changes']), {objects['App.TABLE'], objects['App1.TABLE']})
                tx = str(uuid4())
                client.call('dataset-restore', target='stock', base=map_revision, tx=tx)
                self.assertEqual(activate(tx), stock)
                observe((5, 4, 17, 4), stock)
                self.assertEqual(client.call('dataset-list')['named'], {'stock': stock, 'tuned': map_revision})
                self.assertEqual(client.call('record-stop')['status'], 'COMPLETE')
                session, = client.call('session-list')
                download(client, session, root / 'download')
                if importlib.util.find_spec('PySide6') is not None:
                    self.structured_desktop(root, project, device, keys, objects, stock)
                    observe((5, 4, 17, 4), stock)

            self.assertEqual(sha256(Path(bundle['executable']).read_bytes()).digest(), original_executable)
            expected = {(17, stock), (19, curve_revision), (20, map_revision)}
            recorded, events, lookups = set(), [], set()
            for segment in sorted((root / 'download').glob('*.mf4')):
                data = Mdf(str(segment), convert_after_read=False)
                if 'System.Event.RecordV1' in data:
                    events.extend(bytes(row) for row in data.get_channel_data('System.Event.RecordV1'))
                if 'Calibration.Lookup.RecordV1' in data:
                    for raw in data.get_channel_data('Calibration.Lookup.RecordV1'):
                        revision, x, y, wx, wy, result, *cells = unpack('<32s5d6I', bytes(raw))
                        lookups.add((revision.hex(), x, y, wx, wy, result, tuple(cells)))
                if 'Chain.Map.ParameterRevisionPresent' not in data:
                    continue
                lanes = [data.get_channel_data(f'Chain.Map.ParameterRevision{offset}')
                         for offset in range(0, 32, 8)]
                for number, present, *words in zip(data.get_channel_data('Chain.Map'),
                                                  data.get_channel_data('Chain.Map.ParameterRevisionPresent'), *lanes):
                    if present:
                        recorded.add((number, b''.join(int(word).to_bytes(8, 'big') for word in words).hex()))
            self.assertEqual(recorded, expected)
            self.assertIn((stock, 2, 0, .5, 0, 2, (0, 1, 0, 0, 0, 1)), lookups)
            self.assertIn((map_revision, 1, 1, .5, .5, 3, (0, 1, 0, 1, 0, 1)), lookups)
            checkpoints = checkpoints_from_events(events)
            self.assertEqual(tuple(digest for _, digest in checkpoints), (stock, curve_revision, map_revision, stock))
            download_root = root / 'download'
            catalog_file, = download_root.glob('catalog-*.json')
            catalog = Catalog.load(catalog_file.read_bytes(), 1)
            artifacts = {digest: (download_root / f'dataset-{digest}.json').read_bytes()
                         for _, digest in checkpoints}
            history = CheckpointHistory(catalog, checkpoints, artifacts)
            curve = [history.at(stamp).read(objects['App.TABLE'])['values'][0] for stamp, _ in checkpoints]
            table = [history.at(stamp).read(objects['App1.TABLE'])['values'][0][1] for stamp, _ in checkpoints]
            self.assertEqual((curve, table), ([0, 4, 4, 0], [2, 2, 6, 2]))

            self.exercise_working_restart(root, project, bundle, credentials, keys, objects, stock, map_revision)
            self.exercise_structured_activation_failure(root, project, bundle, credentials, keys, objects, stock)

    def exercise_working_restart(self, root, project, bundle, credentials, keys, objects, stock, tuned):
        from core.datasets.revision import checkpoints_from_events
        from services.calibration.recovery import recover_requests
        from uuid import UUID

        with self.owner(root, credentials, bundle, crash=True) as original, Client(original['endpoint']) as client:
            client.hello(original, keys['operator'])
            self.assertEqual(client.call('dataset-list')['named'], {'stock': stock, 'tuned': tuned})
            tx = str(uuid4())
            client.call('dataset-restore', target='tuned', base=stock, tx=tx)
            self.assertEqual(client.call('prepare', tx=tx), 'PREPARED')
            self.assertEqual(client.call('activate', tx=tx), 'APPLIED')

        with self.owner(root, credentials, bundle, startup_dataset='tuned') as restarted:
            with Client(restarted['endpoint']) as client:
                with self.assertRaises(RemoteError):
                    client.hello(original, keys['operator'])
            with Client(restarted['endpoint']) as client:
                client.hello(restarted, keys['operator'])
                datasets = client.call('dataset-list')
                self.assertEqual(datasets['working'], tuned)
                self.assertEqual(datasets['named'], {'stock': stock, 'tuned': tuned})
                self.assertTrue({stock, tuned} <= set(datasets['history']))
                exported = client.call('dataset-export-cdf', target='stock')
                self.assertEqual(exported['revision'], stock)
                with Client(restarted['endpoint']) as reader:
                    reader.hello(restarted, keys['reader'])
                    self.assertEqual(reader.call('dataset-export-cdf', target='working')['revision'], tuned)
                    with self.assertRaises(RemoteError):
                        reader.call('dataset-import-cdf', name='cdf-stock', base=tuned, hex=exported['hex'])
                with self.assertRaisesRegex(RemoteError, 'Working calibration changed'):
                    client.call('dataset-import-cdf', name='cdf-stock', base=stock, hex=exported['hex'])
                imported = client.call('dataset-import-cdf', name='cdf-stock', base=tuned, hex=exported['hex'])
                self.assertEqual(imported, {'revision': stock, 'working': tuned})
                self.assertEqual(client.call('dataset-list')['named']['cdf-stock'], stock)
                with self.assertRaisesRegex(RemoteError, 'outside this session'):
                    client.call('outcome', tx=tx)
                client.call('record-start', name='restarted')
                signal = objects['Chain.Map']
                client.call('subscribe', object_id=signal)
                deadline = monotonic() + 4
                while not (rows := client.call('measure', object_id=signal)['samples']):
                    self.assertLess(monotonic(), deadline)
                    sleep(.01)
                self.assertEqual({row['parameter_revision'] for row in rows}, {tuned})
                self.assertEqual({row['bits'] for row in rows}, {0x4034000000000000})  # 20.0
                if importlib.util.find_spec('PySide6') is not None:
                    self.structured_desktop(root, project, restarted, keys, objects, tuned, restore_only=True)
                self.assertEqual(client.call('record-stop')['status'], 'COMPLETE')
                session = next(row for row in client.call('session-list') if row['name'] == 'restarted')
                download(client, session, root / 'restart-download')
        requests = recover_requests(root / 'device/calibration.journal')
        self.assertEqual(requests[UUID(tx)], ('operator', tuned, 'APPLIED'))
        events, values = [], set()
        for segment in sorted((root / 'restart-download').glob('*.mf4')):
            data = Mdf(str(segment), convert_after_read=False)
            if 'System.Event.RecordV1' in data:
                events.extend(bytes(row) for row in data.get_channel_data('System.Event.RecordV1'))
            if 'Chain.Map' in data:
                values.update(data.get_channel_data('Chain.Map'))
        self.assertEqual(values, {20.0})
        self.assertEqual([digest for _, digest in checkpoints_from_events(events)], [tuned])
        self.assert_startup_rejected(root, credentials, bundle, 'differs from the verified Working Calibration',
                                     startup_dataset='bundle')
        artifact = root / 'device/calibration.journal.state' / tuned
        artifact.write_bytes(b'corrupt')
        self.assert_startup_rejected(root, credentials, bundle, 'dataset checksum mismatch')
        audit = root / 'device/calibration.journal'
        archived = audit.rename(audit.with_suffix('.offline'))
        self.assert_startup_rejected(root, credentials, bundle, 'deployment audit is missing')
        archived.rename(audit)

    def exercise_structured_activation_failure(self, root, project, bundle, credentials, keys, objects, stock):
        from core.datasets.revision import Dataset, checkpoints_from_events
        from engineering.sysadmin import project as builder
        from engineering.sysadmin.project_process import open_local_project

        with open_local_project(bundle['manifest']) as (native, initial):
            values = {key: initial.read(key) for key in (row['object_id'] for row in native.parameter_bindings)}
            values[objects['App1.BIAS']] = 20
            target = Dataset.create(native.catalog, values)
            send = native.request

            def incomplete_prepare(command):
                return send(command.rsplit(' ', 1)[0] if command.startswith('prepare-bank ') else command)

            with patch.object(native, 'request', side_effect=incomplete_prepare):
                with self.assertRaisesRegex(RuntimeError, 'rejected calibration'):
                    native.prepare(stock, target)
            self.assertEqual(native.revision(), stock)
            self.assertEqual(native.sample(0, 801, bytes.fromhex('0204000000000000'))[0].parameter_revision.hex(),
                             stock)
            native.prepare(stock, target)
            native.abort()

        # Compile the real project runner with a test-only refusal after the primary swap.
        runner = root / 'activation_fault.cpp'
        source = Path(builder.__file__).with_name('project_runner.cpp').read_text()
        activation = '!app->activate()'
        self.assertEqual(source.count(activation), 1)
        runner.write_text(source.replace(activation, 'true', 1))
        compile_step = builder._run

        def build_with_refusal(args, directory):
            return compile_step([str(runner) if arg.endswith('/project_runner.cpp') else arg for arg in args],
                                directory)

        with patch.object(builder, '_run', side_effect=build_with_refusal):
            fault_bundle = build(project)
        fault_root = root / 'fault'
        with self.owner(fault_root, credentials, fault_bundle) as device, Client(device['endpoint']) as client:
            client.hello(device, keys['operator'])
            client.call('record-start', name='refusal')
            tx = str(uuid4())
            client.call('scalar', tx=tx, base=stock, object=objects['App1.BIAS'], value=20)
            self.assertEqual(client.call('prepare', tx=tx), 'PREPARED')
            with self.assertRaisesRegex(RemoteError, 'rejected calibration'):
                client.call('activate', tx=tx)
            self.assertEqual(client.call('outcome', tx=tx), 'IN_DOUBT')
            with self.assertRaisesRegex(RemoteError, 'revision unavailable'):
                client.call('calibration-reconcile', tx=tx)
            deadline = monotonic() + 2
            while client.call('system-status')['operating'] != 'FAULT':
                self.assertLess(monotonic(), deadline)
                sleep(.01)
            self.assertEqual(client.call('record-stop')['status'], 'INCOMPLETE')
        events = []
        for segment in sorted((fault_root / 'device/recordings/refusal').glob('*.mf4')):
            data = Mdf(str(segment), convert_after_read=False)
            if 'System.Event.RecordV1' in data:
                events.extend(bytes(row) for row in data.get_channel_data('System.Event.RecordV1'))
        self.assertEqual([digest for _, digest in checkpoints_from_events(events)], [stock])
        self.assert_startup_rejected(fault_root, credentials, fault_bundle, 'Working Calibration IN_DOUBT',
                                     startup_dataset='bundle')
        self.assert_startup_rejected(root, credentials, fault_bundle, 'different Catalog or deployment')

    def structured_desktop(self, root, project, device, keys, objects, revision, restore_only=False):
        # Each desktop launch has its own Qt event loop and worker lifetimes.
        script = (
            "import json, runpy, sys; from pathlib import Path; "
            "case = runpy.run_path(sys.argv[1])['LocalProjectDeviceTest'](); "
            "case.edit_structured_in_sysadmin(Path(sys.argv[2]), Path(sys.argv[3]), "
            "*json.load(sys.stdin))"
        )
        desktop = subprocess.run(
            [sys.executable, '-X', 'faulthandler', '-c', script, __file__, str(root), str(project)],
            input=json.dumps([device, keys, objects, revision, restore_only]),
            capture_output=True, text=True, timeout=40)
        self.assertEqual(desktop.returncode, 0, desktop.stdout + desktop.stderr)

    def edit_structured_in_sysadmin(self, root, project, device, keys, objects, stock, restore_only):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication
        from engineering.ui.qt_desktop import SysAdmin
        from engineering.ui.workspace import DisplayConfig

        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)
        endpoint = ':'.join(map(str, device['endpoint']))
        admin = SysAdmin(address=endpoint, layout=root / 'authored-calibration.ini')
        admin.show()

        def wait(predicate):
            deadline = monotonic() + 8
            while monotonic() < deadline:
                app.processEvents()
                if predicate():
                    return
                sleep(.01)
            self.fail(admin.statusBar().currentMessage())

        try:
            admin.key.setText(keys['operator'])
            admin.connect_device()
            wait(lambda: admin.device is not None and admin.model.by_id(objects['Chain.Map']) is not None)
            admin.load_project(project)
            wait(lambda: admin.project_path == project)
            if restore_only:
                admin.restore_project_workspace()
                bench = admin.workbench
                wait(lambda: bench.snapshot is not None and bench.key() == objects['App1.TABLE'])
                self.assertEqual(bench.snapshot['revision'], stock)
                self.assertEqual(bench.search.text(), 'App1.TABLE')
                self.assertEqual(bench.plane.currentText(), 'x')
                self.assertFalse(bench.active_cell.isChecked())
                self.assertEqual(len(admin.workspace_displays()), 1)
                return
            admin.save_project()
            wait(lambda: not admin.pending)
            display = DisplayConfig.create('Numeric', 'Native map result', [objects['Chain.Map']])
            admin.create_display(display)
            admin.save_project_workspace()
            wait(lambda: not admin.pending and project.with_suffix('.sysadmin.json').is_file())
            admin.remove_display(display.id)
            admin.load_project(project)
            wait(lambda: not admin.pending)
            admin.restore_project_workspace()
            wait(lambda: display.id in admin.registry.views)
            self.assertEqual(admin.workspace_displays(), (display,))
            # A changed or unavailable Catalog UUID leaves the open workspace intact.
            path = project.with_suffix('.sysadmin.json')
            workspace = json.loads(path.read_bytes())
            workspace['displays'][0]['bindings'] = [str(uuid4())]
            path.write_text(json.dumps(workspace))
            admin.restore_project_workspace()
            wait(lambda: 'No compatible Catalog signal' in admin.statusBar().currentMessage())
            self.assertEqual(admin.workspace_displays(), (display,))
            admin.save_project_workspace()
            wait(lambda: not admin.pending)

            bench = admin.workbench
            admin.workbench_dock.show()
            bench.search.setText('App1.TABLE')
            bench.parameters.setCurrentRow(0)
            wait(lambda: bench.snapshot is not None and bench.key() == objects['App1.TABLE'])
            self.assertIn('Native lookup weights', bench.table.item(0, 1).toolTip())
            bench.table.item(0, 1).setText('6')
            bench.commit()
            wait(lambda: 'CONFIRMED' in bench.state.text() and bench.snapshot['value']['values'][0][1] == 6)
            bench.target.setText('stock')
            bench.restore()
            wait(lambda: bench.snapshot['revision'] == stock and bench.snapshot['value']['values'][0][1] == 2)
            bench.plane.setCurrentText('x')
            bench.active_cell.setChecked(False)
            admin.save_project_workspace()
            wait(lambda: not admin.pending)
            bench.search.setText('')
            bench.active_cell.setChecked(True)
            admin.restore_project_workspace()
            wait(lambda: bench.snapshot is not None and bench.plane.currentText() == 'x' and not bench.active_cell.isChecked())
            self.assertEqual(bench.key(), objects['App1.TABLE'])
            self.assertEqual(bench.search.text(), 'App1.TABLE')

        finally:
            admin.close()
            wait(lambda: admin.closed)

    @staticmethod
    def owner_command(root, credentials, bundle, *, variable_rx=False, recording=None, startup_dataset=None):
        return [sys.executable, '-m', 'engineering.network.host', '--root',
                str(root / 'device'), '--credentials', str(credentials),
                '--authored-project-staging', '--trusted-local-project', bundle['manifest'],
                '--project-rx-payload', '0204000000000000',
                *(['--project-recording', recording] if recording else []),
                *(['--project-variable-rx'] if variable_rx else []),
                *(['--project-startup-dataset', startup_dataset] if startup_dataset else [])]

    @contextmanager
    def owner(self, root, credentials, bundle, *, crash=False, **options):
        with subprocess.Popen(self.owner_command(root, credentials, bundle, **options),
                              stdout=subprocess.PIPE, text=True) as host:
            try:
                self.assertTrue(select.select([host.stdout], [], [], 5)[0])
                device = json.loads(host.stdout.readline())
                self.assertEqual(probe(device['endpoint']), device)
                yield device
            finally:
                if crash:
                    host.kill()
                else:
                    host.terminate()
                host.wait(timeout=10)
            self.assertEqual(host.returncode, -9 if crash else 0)

    def assert_startup_rejected(self, root, credentials, bundle, reason, **options):
        result = subprocess.run(self.owner_command(root, credentials, bundle, **options),
                                capture_output=True, text=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn(reason, result.stderr)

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
            self.assertEqual(result['validation']['executable_sha256'], firmware)
            self.assertEqual(result['validation']['manifest_sha256'], sha256(raw).hexdigest())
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
