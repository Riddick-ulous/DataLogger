from hashlib import sha256
import json
import os
from pathlib import Path
import signal
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest

from engineering.sysadmin.project import build, create, smoke
from services.deployment.manifest import DeploymentManifest


class ProjectBuilder(unittest.TestCase):
    def test_autonomous_native_owner_and_periodic_capture(self):
        import asyncio
        import os
        from struct import unpack_from
        from unittest.mock import patch

        from engineering.network.project_host import open_project_device

        with TemporaryDirectory() as folder:
            project = create(folder)
            spec = json.loads(project.read_bytes())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value', gain=2, period_ns=2_000_000,
                        independent_rx=True,
                        extra_rx=[{'dbc': str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                                   'message': 'Intel', 'signal': 'Value', 'bus': bus}
                                  for bus in (1, 2, 3)])
            project.write_text(json.dumps(spec))
            bundle = build(project)
            payload = bytes.fromhex('0204000000000000')
            with patch.dict(os.environ, {'VCLP_NATIVE_TIMING': '1'}), \
                    open_project_device(bundle['manifest'], Path(folder) / 'calibration.journal',
                                        lambda *_: True, payload, autonomous=True) as host:
                runtime, dataset = host.bank, host.service.active
                deadline = monotonic() + 1
                before = runtime.autonomous_status()
                while not before['executed_releases'] and monotonic() < deadline:
                    sleep(.002)
                    before = runtime.autonomous_status()
                self.assertTrue(before['running'])
                self.assertGreater(before['executed_releases'], 0)
                self.assertTrue(runtime.autonomous_output_valid())
                no_capture_before = runtime.autonomous_counters()
                sleep(.15)
                no_capture_after = runtime.autonomous_counters()
                self.assertGreater(no_capture_after['accepted_commits'],
                                   no_capture_before['accepted_commits'])
                self.assertGreater(no_capture_after['accepted_values'],
                                   no_capture_before['accepted_values'])
                self.assertTrue(no_capture_after['timing_enabled'])
                self.assertGreater(no_capture_after['dispatch_timing_count'], 0)
                self.assertGreater(no_capture_after['dispatch_timing_total_ns'], 0)
                self.assertGreater(no_capture_after['application_timing_count'], 0)
                self.assertGreater(no_capture_after['commit_timing_count'], 0)
                # open_project_device already gates startup on one valid
                # native publication. The latest value may legitimately age
                # out while this test waits for the next management operation.
                observation_start = monotonic()
                with self.assertRaisesRegex(RuntimeError, 'Manual task release'):
                    host.call('frame', {})
                with self.assertRaisesRegex(RuntimeError, 'Manual task release'):
                    runtime.tick(0, 0, None)

                raw_fifo = Path(folder) / 'autonomous-raw-can.fifo'
                os.mkfifo(raw_fifo, 0o600)
                raw_reader = os.open(raw_fifo, os.O_RDONLY | os.O_NONBLOCK)
                try:
                    runtime.send(f'17 {raw_fifo.resolve().as_posix().encode().hex()}')
                    raw_start = runtime.reply().split()
                    self.assertEqual(raw_start[:2], ['raw', '1'])
                    self.assertEqual(len(raw_start), 4)
                    self.assertGreater(int(raw_start[2]), 0)
                    self.assertGreater(int(raw_start[3]), 0)
                    ingress = [
                        (0, 0x321, 0, bytes.fromhex('0204000000000000')),
                        (1, 801, 0, bytes.fromhex('0204000000000000')),
                        (2, 0x7FE, 0, b''),
                        (3, 0x18DAF110, 13, bytes(range(64))),
                    ]
                    stamps = []
                    with patch.object(runtime, 'autonomous_ingress_time',
                                      side_effect=AssertionError('redundant owner time query')):
                        for bus, identifier, flags, payload_bytes in ingress:
                            result = host.call('can-frame', {
                                'bus': bus, 'id': identifier, 'flags': flags,
                                'dlc': {0: 0, 8: 8, 64: 15}[len(payload_bytes)],
                                'payload': payload_bytes.hex()}, engineering=host.engineering)
                            self.assertTrue(result['accepted'])
                            stamps.append(result['rx_ns'])
                    self.assertEqual(stamps, sorted(stamps))
                    runtime.send('18')
                    raw_status = runtime.reply().split()
                    self.assertEqual(raw_status[:4], ['raw', '4', '0', '0'])
                    self.assertEqual(len(raw_status), 6)
                    self.assertGreater(int(raw_status[4]), 0)
                    self.assertGreater(int(raw_status[5]), 0)
                    raw_bytes = b''
                    while True:
                        try:
                            chunk = os.read(raw_reader, 65536)
                        except BlockingIOError:
                            break
                        if not chunk:
                            break
                        raw_bytes += chunk
                    self.assertEqual(len(raw_bytes), 4 * 117)
                    for index, (bus, identifier, flags, payload_bytes) in enumerate(ingress):
                        offset = index * 117
                        frame_id = unpack_from('<I', raw_bytes, offset)[0]
                        source_ns, rx_ns = unpack_from('<QQ', raw_bytes, offset + 4)
                        frame_bus, length, dlc, actual_flags, quality = raw_bytes[offset + 44:offset + 49]
                        self.assertEqual((frame_id, source_ns, rx_ns),
                                         (identifier, stamps[index], stamps[index]))
                        self.assertEqual((frame_bus, length, actual_flags, quality),
                                         (bus, len(payload_bytes), flags, 1))
                        self.assertEqual(raw_bytes[offset + 49:offset + 49 + len(payload_bytes)], payload_bytes)
                        self.assertEqual(dlc, {0: 0, 8: 8, 64: 15}[len(payload_bytes)])
                    closed_fifo = Path(folder) / 'autonomous-raw-closed.fifo'
                    os.mkfifo(closed_fifo, 0o600)
                    closed_reader = os.open(closed_fifo, os.O_RDONLY | os.O_NONBLOCK)
                    runtime.send(f'17 {closed_fifo.resolve().as_posix().encode().hex()}')
                    self.assertTrue(runtime.reply().startswith('raw 1 '))
                    os.close(closed_reader)
                    runtime.receive(0, 0x321, bytes.fromhex('0204000000000000'), 0, 0)
                    runtime.send('18')
                    closed_status = runtime.reply().split()
                    self.assertEqual(closed_status[0], 'raw')
                    self.assertGreater(int(closed_status[2]), 0)
                    self.assertTrue(runtime.autonomous_status()['running'])
                finally:
                    os.close(raw_reader)

                objects = {row['name']: row['object_id']
                           for row in json.loads(runtime.catalog.export())['objects']}
                handle = runtime.catalog.handle(objects['App.Output'])
                task, selected = runtime.capture_task_for((handle,))
                fifo = Path(folder) / 'autonomous-profile-a.fifo'
                os.mkfifo(fifo, 0o600)
                reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
                try:
                    runtime.capture_start(task, fifo, selected, dataset.identity, 8)
                    group_selected, contexts = runtime.capture_group_for((handle,))
                    periodic = Path(folder) / 'autonomous-profile-b.fifo'
                    os.mkfifo(periodic, 0o600)
                    periodic_reader = os.open(periodic, os.O_RDONLY | os.O_NONBLOCK)
                    try:
                        runtime.capture_group_start(0, periodic, 500_000, 0, 4096, 8,
                                                    group_selected, contexts,
                                                    burst_interval_ns=250_000,
                                                    burst_duration_ns=50_000_000)
                        runtime.capture_group_revision(0, dataset.identity)
                        self.assertTrue(runtime.capture_group_burst(0))
                        self.assertEqual(runtime.capture_group_status(0)['interval_ns'], 250_000)
                        sleep(.01)
                        self.assertTrue(runtime.capture_group_burst(0))
                        deadline = monotonic() + 0.15
                        a_bytes = b''
                        b_bytes = b''
                        while monotonic() < deadline:
                            for fd, name in ((reader, 'a'), (periodic_reader, 'b')):
                                try:
                                    chunk = os.read(fd, 65536)
                                except BlockingIOError:
                                    chunk = b''
                                if name == 'a':
                                    a_bytes += chunk
                                else:
                                    b_bytes += chunk
                            sleep(.002)
                        status = runtime.autonomous_status()
                        capture = runtime.capture_group_status(0)
                        self.assertGreater(status['executed_releases'], before['executed_releases'])
                        self.assertGreater(capture['scheduled'], 0)
                        self.assertGreater(capture['accepted'], 0, capture)
                        self.assertGreater(capture['distinct_source_commits'], 0)
                        self.assertGreater(capture['fresh_values'], 0)
                        self.assertLessEqual(capture['distinct_source_commits'], capture['fresh_values'])
                        self.assertGreater(capture['last_capture_monotonic_ns'], 0)
                        self.assertGreater(len(a_bytes), 0)
                        self.assertGreater(len(b_bytes), 0)
                        self.assertEqual(capture['interval_ns'], 500_000)
                        runtime.capture_group_status(0, stop=True)
                        drain_deadline = monotonic() + 1
                        while monotonic() < drain_deadline:
                            capture = runtime.capture_group_status(0)
                            try:
                                chunk = os.read(periodic_reader, 65536)
                            except BlockingIOError:
                                chunk = b''
                            b_bytes += chunk
                            if capture['drained']:
                                break
                            sleep(.001)
                        self.assertTrue(capture['drained'])
                        self.assertEqual(len(b_bytes), capture['accepted'] * 74)
                        source_commits = set()
                        held_rows = 0
                        for offset in range(0, len(b_bytes), 74):
                            capture_ns = unpack_from('<Q', b_bytes, offset + 8)[0]
                            context = unpack_from('<I', b_bytes, offset + 24)[0]
                            source_ns = unpack_from('<Q', b_bytes, offset + 32)[0]
                            dispatch_ns = unpack_from('<Q', b_bytes, offset + 40)[0]
                            commit = unpack_from('<Q', b_bytes, offset + 48)[0]
                            release = unpack_from('<Q', b_bytes, offset + 56)[0]
                            revision_ref = unpack_from('<I', b_bytes, offset + 64)[0]
                            quality, held = b_bytes[offset + 72:offset + 74]
                            self.assertGreaterEqual(capture_ns, dispatch_ns)
                            self.assertGreaterEqual(dispatch_ns, source_ns)
                            self.assertEqual(context, 1)
                            self.assertGreater(commit, 0)
                            self.assertGreater(release, 0)
                            self.assertEqual(revision_ref, 1)
                            self.assertTrue(quality & 1)
                            self.assertIn(held, (0, 1))
                            source_commits.add(commit)
                            held_rows += held
                        self.assertGreater(len(source_commits), 0)
                        self.assertGreater(held_rows, 0)
                        capture_a = runtime.capture_status_details(task, stop=True)
                        drain_deadline = monotonic() + 1
                        while not capture_a['drained'] and monotonic() < drain_deadline:
                            sleep(.001)
                            capture_a = runtime.capture_status_details(task)
                        accepted_a, lost_a = capture_a['accepted'], capture_a['lost']
                        while True:
                            try:
                                chunk = os.read(reader, 65536)
                            except BlockingIOError:
                                break
                            if not chunk:
                                break
                            a_bytes += chunk
                        self.assertGreater(accepted_a, 0)
                        self.assertTrue(capture_a['drained'])
                        # Profile A's fixed 60-byte header plus F64 bits and
                        # quality/reserved bytes is 70 bytes per commit.
                        self.assertEqual(len(a_bytes), accepted_a * 70)
                        self.assertEqual(lost_a, 0)
                        coherent_values = []
                        for offset in range(0, len(a_bytes), 70):
                            dispatch_ns = unpack_from('<Q', a_bytes, offset + 8)[0]
                            source_ns = unpack_from('<Q', a_bytes, offset + 24)[0]
                            commit = unpack_from('<Q', a_bytes, offset + 32)[0]
                            value = unpack_from('<d', a_bytes, offset + 60)[0]
                            quality = a_bytes[offset + 68]
                            self.assertGreaterEqual(dispatch_ns, source_ns)
                            self.assertGreater(commit, 0)
                            self.assertTrue(quality & 1)
                            self.assertFalse(quality & ~3)
                            coherent_values.append(value)
                        self.assertTrue(coherent_values)
                        self.assertEqual(coherent_values[-1], 4.0)

                        failed_fifo = Path(folder) / 'autonomous-profile-a-closed.fifo'
                        os.mkfifo(failed_fifo, 0o600)
                        failed_reader = os.open(failed_fifo, os.O_RDONLY | os.O_NONBLOCK)
                        runtime.capture_start(task, failed_fifo, selected, dataset.identity, 8)
                        releases_before_reader_close = runtime.autonomous_status()['executed_releases']
                        os.close(failed_reader)
                        sleep(.04)
                        runtime.send(f'capture-stop {task}')
                        stop_reply = runtime.reply().split()
                        self.assertEqual(stop_reply[0], 'capture')
                        self.assertEqual(len(stop_reply), 9)
                        self.assertGreater(int(stop_reply[7]), 0)
                        self.assertGreater(int(stop_reply[8]), 0)
                        self.assertGreater(runtime.autonomous_status()['executed_releases'],
                                           releases_before_reader_close)
                        failed_status = runtime.capture_status_details(task)
                        drain_deadline = monotonic() + 1
                        while not failed_status['drained'] and monotonic() < drain_deadline:
                            sleep(.001)
                            failed_status = runtime.capture_status_details(task)
                        self.assertTrue(failed_status['drained'])
                        self.assertTrue(failed_status['failed'])
                        self.assertGreater(failed_status['lost'], 0)

                        restarted_fifo = Path(folder) / 'autonomous-profile-a-restarted.fifo'
                        os.mkfifo(restarted_fifo, 0o600)
                        restarted_reader = os.open(restarted_fifo, os.O_RDONLY | os.O_NONBLOCK)
                        try:
                            runtime.capture_start(task, restarted_fifo, selected, dataset.identity, 8)
                            sleep(.04)
                            restarted_status = runtime.capture_status_details(task, stop=True)
                            self.assertGreater(restarted_status['stop_monotonic_ns'], 0)
                            drain_deadline = monotonic() + 1
                            while not restarted_status['drained'] and monotonic() < drain_deadline:
                                sleep(.001)
                                restarted_status = runtime.capture_status_details(task)
                            restarted_bytes = b''
                            while True:
                                try:
                                    chunk = os.read(restarted_reader, 65536)
                                except BlockingIOError:
                                    break
                                if not chunk:
                                    break
                                restarted_bytes += chunk
                            self.assertTrue(restarted_status['drained'])
                            self.assertFalse(restarted_status['failed'])
                            self.assertGreater(restarted_status['accepted'], 0)
                            self.assertEqual(len(restarted_bytes), restarted_status['accepted'] * 70)
                        finally:
                            os.close(restarted_reader)
                        from engineering.network.host import HostService
                        route = host.measurement_ids[objects['App.Output']]
                        measurement_token = host.acquisition.open(
                            'autonomous-measurement', expires_ns=host.tick + 1_000_000_000,
                            now_ns=host.tick)
                        host.acquisition.subscribe(measurement_token, route, interval_ns=0, depth=64)
                        host.sync_native_publications()
                        self.assertGreaterEqual(host.native_publication_receiver.max_blocks_per_cycle, 13)
                        service = HostService(host, Path(folder) / 'service', {'operator': 'test-key'})
                        acquisitions = []
                        acquire = host.acquire
                        host.acquire = lambda now: (acquisitions.append((now, host.tick)), acquire(now))[1]
                        forbidden = {'frame', 'tick', 'sample', 'capture-group-sample'}
                        control_commands = []
                        call = host.call
                        def tracked_call(command, *args, **kwargs):
                            control_commands.append(command)
                            if command in forbidden:
                                raise AssertionError(f'autonomous service attempted {command}')
                            return call(command, *args, **kwargs)
                        host.call = tracked_call

                        async def service_window():
                            task = asyncio.create_task(service.tick())
                            await asyncio.sleep(.06)
                            task.cancel()
                            with self.assertRaises(asyncio.CancelledError):
                                await task

                        asyncio.run(service_window())
                        self.assertGreater(service.frames, 0)
                        self.assertEqual(len(acquisitions), service.frames)
                        self.assertTrue(all(now == owner_time for now, owner_time in acquisitions))
                        self.assertFalse(forbidden.intersection(control_commands))
                        measurements, measurement_drops = host.acquisition.drain(
                            measurement_token, route, now_ns=host.tick)
                        self.assertTrue(measurements)
                        self.assertEqual(measurement_drops, 0)
                        host.acquisition.close(measurement_token)
                        host.sync_native_publications()
                        self.assertIsNone(service.fault)
                        os.kill(runtime.process.pid, signal.SIGSTOP)
                        sleep(.03)
                        os.kill(runtime.process.pid, signal.SIGCONT)
                        recovery_deadline = monotonic() + 1
                        delayed_status = runtime.autonomous_status()
                        while delayed_status['missed_releases'] == 0 and monotonic() < recovery_deadline:
                            sleep(.002)
                            delayed_status = runtime.autonomous_status()
                        self.assertGreater(delayed_status['missed_releases'], 0)
                        self.assertLess(delayed_status['time_divergence_ns'], -10_000_000)
                        final_status = runtime.autonomous_status()
                        self.autonomous_metrics = {
                            'wall_elapsed_ns': int((monotonic() - observation_start) * 1_000_000_000),
                            'owner_elapsed_ns': final_status['elapsed_ns'],
                            'owner_executed': final_status['executed_releases'],
                            'owner_missed': final_status['missed_releases'],
                            'owner_last_lateness_ns': final_status['last_lateness_ns'],
                            'owner_max_lateness_ns': final_status['max_lateness_ns'],
                            'profile_b_interval_ns': capture['interval_ns'],
                            'profile_b_scheduled': capture['scheduled'],
                            'profile_b_accepted': capture['accepted'],
                            'profile_b_fresh_values': capture['fresh_values'],
                            'profile_b_distinct_source_commits': capture['distinct_source_commits'],
                            'profile_b_missed': capture['missed'],
                            'profile_b_max_lateness_ns': capture['max_lateness_ns'],
                            'profile_b_unavailable': capture['unavailable'],
                            'profile_b_lost': capture['lost'],
                            'profile_b_high_water': capture['high_water'],
                            'profile_b_pool_bytes': capture['pool_bytes'],
                            'profile_b_fifo_distinct_source_commits': len(source_commits),
                            'profile_b_held_rows': held_rows,
                        }
                        self.assertEqual(runtime.request('autonomous-stop'), 'autonomous 0')
                        stopped = runtime.autonomous_status()
                        self.assertFalse(stopped['running'])
                        with self.assertRaisesRegex(RuntimeError, 'start rejected'):
                            runtime.start_autonomous()
                        sleep(.01)
                        self.assertEqual(runtime.autonomous_status()['executed_releases'],
                                         stopped['executed_releases'])
                    finally:
                        os.close(periodic_reader)
                finally:
                    os.close(reader)

    def test_edit_build_and_run_actual_native_source(self):
        with TemporaryDirectory() as folder:
            project = create(folder)
            spec = json.loads(project.read_bytes())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value', gain=2)
            project.write_text(json.dumps(spec))
            first = build(project)
            self.assertEqual(first['host_build']['profile'], 'debug')
            self.assertEqual(first['host_build']['optimization_flags'], ['-O0'])
            self.assertTrue(all('-O0' in command for command in first['host_build']['commands']))
            self.assertEqual(first['host_build']['executable_sha256'],
                             sha256(Path(first['executable']).read_bytes()).hexdigest())
            raw = Path(first['manifest']).read_bytes()
            manifest = DeploymentManifest.parse(raw)
            _, firmware, (descriptor,) = manifest.components[0]
            artifacts = Path(first['manifest']).parent
            config = (artifacts / descriptor).read_bytes()
            self.assertEqual(sha256(config).hexdigest(), descriptor)
            self.assertEqual(config, (artifacts / 'project-config.json').read_bytes())
            descriptor_data = json.loads(config)
            self.assertEqual(descriptor_data['firmware'], 'sha256:' + firmware)
            self.assertEqual(descriptor_data['bindings']['catalog_sha256'], manifest.catalog)
            self.assertEqual(descriptor_data['rx_route']['identifier'], 801)
            self.assertIs(descriptor_data['can_tx'], False)
            self.assertEqual(smoke(first['executable'], '0204000000000000'), 4)
            spec['gain'] = 4
            project.write_text(json.dumps(spec))
            second = build(project)
            self.assertEqual(smoke(second['executable'], '0204000000000000'), 8)
            self.assertNotEqual(first['identity'], second['identity'])


    def test_running_authored_project_calibrates_and_records_without_recompile(self):
        from struct import unpack
        from uuid import uuid4

        from mdfreader import Mdf

        from engineering.common.session import EngineeringSession
        from engineering.sysadmin.project_process import open_local_project
        from services.calibration.local import LocalCalibration
        from services.capture.raw import RawFrame
        from services.mdf.segment_writer import SegmentWriter, Window

        with TemporaryDirectory() as folder:
            root = Path(folder)
            project = create(root)
            source = root / 'app.c'
            source.write_text(source.read_text().replace('value *= gain;', 'value = value * gain + 3;'))
            spec = json.loads(project.read_bytes())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value', gain=2, period_ns=20_000_000)
            project.write_text(json.dumps(spec))
            bundle = build(project)
            artifacts = Path(bundle['manifest']).parent
            executable = Path(bundle['executable'])
            original = sha256(executable.read_bytes()).hexdigest()
            payload = bytes.fromhex('0204000000000000')
            events = []
            allow = lambda actor, action, _: actor == 'operator' or action.lower() in {'open', 'read'}
            with open_local_project(bundle['manifest']) as (runtime, initial):
                calibration = LocalCalibration(runtime.catalog, initial, runtime,
                                               authorize=allow, journal=events.append)
                operator = EngineeringSession('operator', calibration=calibration, authorize=allow)
                reader = EngineeringSession('reader', calibration=calibration, authorize=allow)
                rows = [runtime.frame(payload), runtime.frame(payload)]
                with self.assertRaises(PermissionError):
                    reader.stage_scalar(uuid4(), initial.identity, runtime.gain, 4, rows[-1].dispatch_ns)
                tx = uuid4()
                boundary = rows[-1].dispatch_ns
                operator.stage_scalar(tx, initial.identity, runtime.gain, 4, boundary)
                operator.prepare(tx, boundary)
                rows.append(runtime.frame(payload))
                operator.activate_at_boundary(tx, rows[-1].dispatch_ns)
                rows.extend(runtime.frame(payload) for _ in range(2))
                updated = calibration.active
                self.assertEqual(runtime.revision(), updated.identity)

            self.assertEqual(sha256(executable.read_bytes()).hexdigest(), original)
            self.assertEqual([row.commit for row in rows], [1, 2, 3, 4, 5])
            self.assertEqual([row.dispatch_ns for row in rows], [i * 20_000_000 for i in range(1, 6)])
            self.assertEqual([row.parameter_revision.hex() for row in rows],
                             [initial.identity] * 3 + [updated.identity] * 2)
            values = [unpack('<d', row.bits.to_bytes(8, 'little'))[0] for row in rows]
            self.assertEqual(values, [7, 7, 7, 11, 11])
            self.assertEqual(events[-1].phase, 'COMMIT')
            recording = root / 'recording'
            writer = SegmentWriter(recording, {rows[0].slot: 'App.Output'},
                                   catalog=runtime.catalog, datasets=(initial, updated), dataset_group=uuid4())
            raw = tuple(RawFrame(row.boot.hex(), 0, index, 0, row.source_ns, row.dispatch_ns,
                                 1, payload, False, False, 801, 8)
                        for index, row in enumerate(rows, 1))
            self.assertTrue(writer.submit(Window(tuple(rows), raw, end_ns=rows[-1].dispatch_ns)))
            self.assertEqual(writer.close()['status'], 'COMPLETE')
            data = Mdf(str(next(recording.glob('*.mf4'))), convert_after_read=False)
            self.assertEqual(list(data.get_channel_data('App.Output')), values)
            self.assertEqual([bytes(item)[:8] for item in data.get_channel_data('CAN_DataFrame.DataBytes')],
                             [payload] * 5)

            executable.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'failed verification'):
                with open_local_project(artifacts / 'manifest.json'):
                    self.fail('modified executable was accepted')
