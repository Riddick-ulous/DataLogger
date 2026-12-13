"""Accelerated logical-time checks through the native owner and Python MDF writer."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from engineering.cli.__main__ import open_host
from services.session.library import open_session


BUILD = Path('build/host')
MS = 1_000_000


def table(*rows):
    return {'schema': 1, 'generation': 1, 'selections': list(rows)}


@unittest.skipUnless((BUILD / 'vclp_virtual_runtime').is_file(), 'native host required')
class ConnectedLogging(unittest.TestCase):
    def test_native_periodic_held_and_source_event(self):
        from mdfreader import Mdf

        with TemporaryDirectory() as directory:
            root = Path(directory)
            with open_host(BUILD, root / 'journal', uuid4().hex, 'operator', editable=True) as host:
                ids = {row['name']: row['object_id'] for row in host.call('catalog', {}, now=0)}
                slow, fast = 'Signal.Value1', 'Signal.Sequence.u8'
                declaration = table(dict(object_id=ids[slow], mode='periodic', interval_ns=20*MS),
                                    dict(object_id=ids[fast], mode='source_event', interval_ns=10*MS))
                host.call('record-start', {'path': str(root / 'run'), 'logging_table': declaration}, now=0)
                host.call('frame', {}, now=0)
                host.acquire(20*MS)
                host.call('frame', {}, now=25*MS)
                host.acquire(40*MS)
                host.acquire(82*MS)  # 60 ms was missed, capture the 80 ms slot at 82 ms.
                result = host.call('record-stop', {}, now=82*MS)
            self.assertEqual(result['status'], 'INCOMPLETE')
            self.assertEqual(result['logging']['sources'][ids[slow]]['missed'], 1)
            session = open_session(root / 'run')
            captures, schedules, dispatch, commits, held, source_events = [], [], [], [], [], []
            for entry in session.manifest['segments']:
                recording = Mdf(str(session.segment(entry)), convert_after_read=False, no_data_loading=False)
                for name, items in [('CaptureNs', captures), ('ScheduledNs', schedules),
                                    ('DispatchNs', dispatch), ('Commit', commits), ('Held', held)]:
                    name = f'{slow}.{name}'
                    if name in recording:
                        items.extend(map(int, recording.get_channel_data(name)))
                if fast in recording:
                    source_events.extend(map(int, recording.get_channel_data(fast)))
            self.assertEqual(captures, [0, 20*MS, 40*MS, 82*MS])
            self.assertEqual(schedules, [0, 20*MS, 40*MS, 80*MS])
            self.assertEqual(dispatch, [0, 0, 25*MS, 25*MS])
            self.assertEqual(commits, [commits[0], commits[0], commits[2], commits[2]])
            self.assertNotEqual(commits[0], commits[2])
            self.assertEqual(held, [0, 1, 1, 1])
            self.assertEqual(source_events, [1, 2])

    def test_empty_user_table_records_authoritative_core(self):
        from mdfreader import Mdf

        with TemporaryDirectory() as directory:
            root = Path(directory)
            with open_host(BUILD, root / 'journal', uuid4().hex, 'operator', editable=True) as host:
                host.call('record-start', {'path': str(root / 'run'), 'logging_table': table()}, now=0)
                host.call('frame', {}, now=0)
                host.acquire(10**9)
                result = host.call('record-stop', {}, now=10**9)
            self.assertEqual(result['status'], 'COMPLETE')
            session = open_session(root / 'run')
            self.assertEqual(len(session.manifest['context']['mandatory_core']), 76)
            core_count = 0
            for entry in session.manifest['segments']:
                recording = Mdf(str(session.segment(entry)), convert_after_read=False, no_data_loading=False)
                if 'System.Can.0.Rx' in recording:
                    self.assertEqual(int(recording.get_channel_data('System.Can.0.Rx')[0]), 1)
                    self.assertEqual(int(recording.get_channel_data('System.Can.0.Rx.Quality')[0]), 1)
                    core_count += 1
            self.assertEqual(core_count, 2)
