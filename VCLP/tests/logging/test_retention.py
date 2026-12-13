"""Hybrid retention over verified MDF files from the native host."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from uuid import uuid4

from engineering.cli.__main__ import open_host
from services.mdf.segment_writer import Window, recover_capture
from services.session.library import open_session
from test_connected import BUILD, table


SEC = 10**9
QUOTA = {'bytes': 192 * 256 * 1024, 'bytes_per_second': 256 * 1024, 'event_slots': 2}


def start(host, root, profile=QUOTA):
    value = '00000000-0000-0000-0000-000000000002'
    options = table(dict(object_id=value, mode='periodic', interval_ns=SEC))
    host.call('record-start', {'path': str(root / 'run'), 'logging_table': options, 'retention': profile}, now=0)


@unittest.skipUnless((BUILD / 'vclp_virtual_runtime').is_file(), 'native host required')
class HybridRetention(unittest.TestCase):
    def test_owner_exit_preserves_immutable_history_and_reports_unknown_tail(self):
        import select
        import signal
        import subprocess
        import sys
        from services.mdf.segment_writer import SegmentWriter

        with TemporaryDirectory() as directory:
            root = Path(directory) / 'run'
            program = """
import sys
from pathlib import Path
from threading import Event
from services.mdf.segment_writer import SegmentWriter, Window
writer = SegmentWriter(Path(sys.argv[1]), {}, session_context={'boot': 'a', 'started_ns': 0})
writer.submit(Window(end_ns=10, terminal_loss=1))
writer.queue.join()
def stall(phase):
    if phase == 'after_segment_rename':
        print('stalled', flush=True)
        Event().wait()
writer.stage_hook = stall
writer.submit(Window(end_ns=20, terminal_loss=1))
writer.queue.join()
"""
            with subprocess.Popen([sys.executable, '-c', program, str(root)], stdout=subprocess.PIPE,
                                  text=True) as process:
                try:
                    self.assertTrue(select.select([process.stdout], [], [], 5)[0])
                    self.assertEqual(process.stdout.readline().strip(), 'stalled')
                finally:
                    process.kill()
                    self.assertEqual(process.wait(timeout=5), -signal.SIGKILL)
            session = open_session(root)
            segment = session.segment(session.manifest['segments'][0])
            before = segment.read_bytes()
            report = recover_capture(root)
            self.assertEqual((report['status'], report['session_id']), ('INCOMPLETE', str(session.identity)))
            self.assertEqual(report['discontinuity'], {
                'reason': 'UNFINALIZED_WRITER', 'last_verified_segment': 'segment_000000.mf4',
                'last_verified_end_ns': 10, 'terminal_loss_reported': None, 'unverified_tail_end_ns': None,
            })
            self.assertEqual(report['scan']['orphan'], ['segment_000001.mf4'])
            with self.assertRaises(FileExistsError):
                SegmentWriter(root, {}, session_context={'boot': 'b', 'started_ns': 0})
            self.assertEqual(segment.read_bytes(), before)

    def test_two_events_retrigger_release_and_exact_60_second_windows(self):
        from mdfreader import Mdf

        with TemporaryDirectory() as directory:
            root = Path(directory)
            with open_host(BUILD, root / 'journal', uuid4().hex, 'operator', editable=True) as host:
                start(host, root)
                for seconds in range(146):
                    now = seconds * SEC
                    host.call('frame', {}, now=now)
                    if seconds in (60, 65, 82):
                        event = 'launch' if seconds < 82 else 'lap'
                        self.assertEqual(host.call('record-trigger', {'event': event}, now=now)['status'], 'QUEUED')
                    host.writer.queue.join()
                snapshot = open_session(root / 'run')
                retention = snapshot.metadata['retention']
                launch, lap = (retention['events'][name] for name in ('launch', 'lap'))
                self.assertEqual((launch['start_ns'], launch['end_ns']), (0, 125*SEC))
                self.assertEqual(launch['triggers_ns'], [60*SEC, 65*SEC])
                self.assertEqual((lap['start_ns'], lap['end_ns']), (22*SEC, 142*SEC))
                self.assertEqual((lap['available_from_ns'], lap['available_through_ns']), (22*SEC, 142*SEC))
                self.assertEqual(lap['status'], 'AVAILABLE')
                # Independently read every user capture in the retained lap.
                by_name = {entry['name']: entry for entry in snapshot.manifest['segments']}
                observed = []
                for name in lap['segments']:
                    recording = Mdf(str(snapshot.segment(by_name[name])), convert_after_read=False)
                    if 'Signal.Value1.CaptureNs' in recording:
                        observed.extend(map(int, recording.get_channel_data('Signal.Value1.CaptureNs')))
                self.assertEqual(observed, [i*SEC for i in range(22, 143)])
                host.call('record-trigger', {'event': 'overbooked'}, now=145*SEC)
                host.writer.queue.join()
                self.assertEqual(host.call('record-status', {}, now=145*SEC)['last_retention_operation']['status'],
                                 'REJECTED')
                host.call('record-release', {'event': 'launch'}, now=145*SEC)
                host.writer.queue.join()
                result = host.call('record-stop', {}, now=145*SEC)
            self.assertEqual(result['status'], 'COMPLETE')
            self.assertGreater(result['retention']['evicted_segments'], 0)
            print('Hybrid logical profile:', {key: result['retention'][key] for key in
                                              ('retained_segments', 'retained_bytes', 'evicted_segments')},
                  'writer queue peak:', result['observed_queue_peak'])
            after = open_session(root / 'run')
            self.assertEqual(after.status, 'COMPLETE')
            self.assertEqual(after.metadata['retention']['events']['lap']['segments'], lap['segments'])
            self.assertEqual(after.metadata['retention']['events']['launch']['status'], 'RELEASED')
            self.assertEqual(len(recover_capture(root / 'run')['segments']), result['segments'])

    def test_native_rising_edge_enables_admitted_burst_and_conditional_delta(self):
        from mdfreader import Mdf

        with TemporaryDirectory() as directory:
            root = Path(directory)
            with open_host(BUILD, root / 'journal', uuid4().hex, 'operator', editable=True) as host:
                ids = {row['name']: row['object_id'] for row in host.call('catalog', {}, now=0)}
                gate = ids['Signal.Sequence.bool']
                period = dict(object_id=ids['Signal.Value1'], mode='periodic', interval_ns=100_000_000,
                              burst_interval_ns=10_000_000, burst_duration_ns=40_000_000)
                condition = dict(object_id=ids['Signal.Sequence.u64'], mode='delta', interval_ns=10_000_000,
                                 delta=2, hysteresis=1, condition=gate)
                rule = dict(id='armed', condition=gate, mode='rising', debounce_ns=0, holdoff_ns=SEC)
                host.call('record-start', {'path': str(root / 'run'), 'logging_table': table(period, condition),
                                           'retention': QUOTA, 'trigger_rules': [rule]}, now=0)
                for tick in range(7):
                    host.call('frame', {}, now=tick*10_000_000)
                    host.writer.queue.join()
                report = host.call('record-stop', {}, now=60_000_000)
            self.assertEqual(report['retention']['events']['armed-1']['triggers_ns'], [20_000_000])
            self.assertEqual(report['status'], 'INCOMPLETE')  # Operator stopped inside the post window.
            sampled, changed = [], []
            session = open_session(root / 'run')
            for entry in session.manifest['segments']:
                recording = Mdf(str(session.segment(entry)), convert_after_read=False)
                if 'Signal.Value1.CaptureNs' in recording:
                    sampled.extend(map(int, recording.get_channel_data('Signal.Value1.CaptureNs')))
                if 'Signal.Sequence.u64' in recording:
                    changed.extend(map(int, recording.get_channel_data('Signal.Sequence.u64')))
            self.assertEqual(sampled, [0, 30_000_000, 40_000_000, 50_000_000, 60_000_000])
            self.assertEqual(changed, [1, 3, 5, 7])

    def test_stalled_writer_preserves_core_and_calibration_lanes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            enter, resume = Event(), Event()
            with open_host(BUILD, root / 'journal', uuid4().hex, 'operator', editable=True) as host:
                start(host, root)
                host.writer.queue.join()

                def stall(phase):
                    if phase == 'after_open_sync':
                        enter.set()
                        if not resume.wait(5):
                            raise RuntimeError('Test did not release stalled writer')

                host.writer.stage_hook = stall
                try:
                    host.call('frame', {}, now=0)
                    self.assertTrue(enter.wait(5))
                    host.call('record-trigger', {'event': 'early'}, now=0)
                    for _ in range(9):
                        host.writer.submit(Window(terminal_loss=1, end_ns=0))
                    self.assertEqual(host.writer.dropped, 1)
                    host.acquire(SEC)
                    self.assertEqual(host.writer.dropped_core, 0)
                    tx = str(uuid4())
                    active = host.call('status', {}, now=SEC)['active_revision']
                    gain = '00000000-0000-0000-0000-000000000003'
                    host.call('scalar', {'tx': tx, 'base': active, 'object': gain, 'value': 3.0}, now=SEC)
                    host.call('prepare', {'tx': tx}, now=SEC)
                    self.assertEqual(host.call('activate', {'tx': tx}, now=SEC), 'APPLIED')
                finally:
                    resume.set()
                host.writer.queue.join()
                result = host.call('record-stop', {}, now=SEC)
            self.assertEqual(result['status'], 'INCOMPLETE')
            self.assertGreaterEqual(result['loss_spans']['queue']['windows'], 1)
            event = result['retention']['events']['early']
            self.assertEqual((event['start_ns'], event['available_from_ns'], event['end_ns']),
                             (-60*SEC, 0, 60*SEC))

    def test_calibration_artifact_reservation_releases_after_cancellation(self):
        import json
        from core.datasets.revision import Dataset

        with TemporaryDirectory() as directory:
            root = Path(directory)
            with open_host(BUILD, root / 'journal', uuid4().hex, 'operator', editable=True) as host:
                start(host, root)
                host.writer.queue.join()
                prior = host.writer.artifact_bytes
                active = json.loads(host.service.active.serialized)['parameters']
                active['00000000-0000-0000-0000-000000000003'] = 3.0
                candidate = Dataset.create(host.bank.catalog, active)
                host.writer.reserve_calibration(candidate)
                self.assertEqual(host.writer.artifact_bytes, prior + len(candidate.serialized))
                host.writer.finish_calibration()
                self.assertEqual(host.writer.artifact_bytes, prior)
                original_limit = host.writer.artifact_budget
                host.writer.artifact_budget = prior
                with self.assertRaisesRegex(ValueError, 'artifact retention reservation exhausted'):
                    host.writer.reserve_calibration(candidate)
                self.assertEqual(host.writer.artifact_bytes, prior)
                host.writer.artifact_budget = original_limit
                host.writer.reserve_calibration(candidate)
                host.writer.finish_calibration()
                self.assertEqual(host.writer.artifact_bytes, prior)

    def test_exhaustion_and_interrupted_finalization_keep_manifest_evidence(self):
        for interrupt in (False, True):
            with self.subTest(interrupt=interrupt), TemporaryDirectory() as directory:
                root = Path(directory)
                with open_host(BUILD, root / 'journal', uuid4().hex, 'operator', editable=True) as host:
                    profile = QUOTA if interrupt else dict(QUOTA, bytes_per_second=4096, bytes=4096*192)
                    start(host, root, profile)
                    host.writer.queue.join()
                    before = recover_capture(root / 'run')['segments']

                    def fail(phase):
                        if phase == 'after_segment_rename':
                            raise OSError('Interrupted after segment rename')

                    if interrupt:
                        host.writer.stage_hook = fail
                    host.call('frame', {}, now=0)
                    result = host.call('record-stop', {}, now=0)
                recovered = recover_capture(root / 'run')
                self.assertEqual(result['status'], 'INCOMPLETE')
                self.assertEqual(recovered['status'], 'INCOMPLETE')
                self.assertEqual(recovered['segments'], before)
                self.assertTrue(recovered['scan']['orphan' if interrupt else 'open'])

    def test_active_download_pin_survives_rolling_eviction_and_releases(self):
        from base64 import b64decode
        from hashlib import sha256
        from unittest.mock import patch
        from services.session.transfer import transfer

        with TemporaryDirectory() as directory:
            root = Path(directory)
            with open_host(BUILD, root / 'journal', uuid4().hex, 'operator', editable=True) as host:
                start(host, root)
                host.call('frame', {}, now=0)
                host.writer.queue.join()
                session = open_session(root / 'run')
                query = dict(name='run', identity=str(session.identity))
                lease = {}
                files = transfer(root, 'session-files', query | {'active': True}, lease, active_writer=host.writer)
                other = {}
                transfer(root, 'session-files', query | {'active': True}, other, active_writer=host.writer)
                with self.assertRaisesRegex(ValueError, 'reader admission'):
                    transfer(root, 'session-files', query | {'active': True}, {}, active_writer=host.writer)
                transfer(root, 'session-release', {}, other)
                first = next(file for file in files if file['name'].endswith('.mf4'))
                read = query | {'artifact': first['name'], 'sha256': first['sha256']}
                body = b64decode(transfer(root, 'session-read', read | {'offset': 0}, lease))
                for i in range(1, 64):
                    host.call('frame', {}, now=i*SEC)
                    host.writer.queue.join()
                self.assertTrue((root / 'run' / first['name']).is_file())
                resumed = b64decode(transfer(root, 'session-read', read | {'offset': 12}, lease))
                self.assertEqual(body[:12] + resumed, body)
                self.assertEqual(sha256(body).hexdigest(), first['sha256'])
                transfer(root, 'session-release', {}, lease)
                with patch('services.storage.retention.monotonic_ns', return_value=100):
                    # The old artifact is still published and can be re-admitted.
                    transfer(root, 'session-files', query | {'active': True}, lease, active_writer=host.writer)
                    self.assertEqual(b64decode(transfer(root, 'session-read', read | {'offset': 12}, lease)), resumed)
                with patch('services.storage.retention.monotonic_ns', return_value=100 + 120*SEC):
                    with self.assertRaisesRegex(ValueError, 'lease expired'):
                        transfer(root, 'session-read', read | {'offset': 12}, lease)
                host.call('frame', {}, now=64*SEC)
                host.writer.queue.join()
                self.assertFalse((root / 'run' / first['name']).exists())
                transfer(root, 'session-files', query | {'active': True}, lease, active_writer=host.writer)
                with self.assertRaisesRegex(ValueError, 'outside the verified session'):
                    transfer(root, 'session-read', read | {'offset': 12}, lease)
                transfer(root, 'session-release', {}, lease)
                self.assertGreater(host.writer.segments, len(session.manifest['segments']))

    def test_reader_storage_reservation_and_monotonic_expiry(self):
        from unittest.mock import patch
        from services.storage.retention import Retention, RetentionProfile

        profile = RetentionProfile(62*1024, 1024, 1)
        store = Retention(profile, 0)
        manifest = {'segments': [{'name': 'segment_000001.mf4', 'size': 1}],
                    'retention': {'events': {}}}
        with self.assertRaisesRegex(ValueError, 'storage reservation'):
            store.admit_reader(manifest)
        store = Retention(RetentionProfile(63*1024, 1024, 1), 0)
        with patch('services.storage.retention.monotonic_ns', return_value=100):
            token = store.admit_reader(manifest, ttl_ns=10)
            self.assertTrue(store.reader_valid(token))
        with patch('services.storage.retention.monotonic_ns', return_value=110):
            self.assertFalse(store.reader_valid(token))

    def test_run_identity_survives_collision_and_restart(self):
        from services.mdf.segment_writer import SegmentWriter

        with TemporaryDirectory() as directory:
            root = Path(directory)
            session_context = {'started_ns': 0}
            SegmentWriter(root / 'run', {}, session_context=session_context).close()
            first = open_session(root / 'run')
            with self.assertRaises(FileExistsError):
                SegmentWriter(root / 'run', {}, session_context=session_context)
            (root / 'run-counter.tmp').write_bytes(b'{')
            SegmentWriter(root / 'run-restart', {}, session_context=session_context).close()
            second = open_session(root / 'run-restart')
            self.assertEqual((first.metadata['run_counter'], second.metadata['run_counter']), (1, 3))
            self.assertNotEqual(first.identity, second.identity)
