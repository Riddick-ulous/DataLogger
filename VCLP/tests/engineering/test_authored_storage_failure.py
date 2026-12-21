"""Inject failure at the recorder's publication boundary with a live authored owner."""
from errno import ENOSPC
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from mdfreader import Mdf

from engineering.network.project_host import open_project_device
from engineering.sysadmin.project import build, create
from services.mdf.segment_writer import recover_capture


class AuthoredStorageFailureTest(TestCase):
    def test_native_commits_continue_after_failed_segment_publication(self):
        def storage_fault(stage):
            if stage == 'after_segment_rename':
                raise OSError(ENOSPC, 'injected manifest publication failure')

        with TemporaryDirectory() as folder:
            root = Path(folder)
            project = create(root)
            config = json.loads(project.read_bytes())
            config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                          message='Intel', signal='Value', log_interval_ns=10_000_000)
            project.write_text(json.dumps(config))
            bundle = build(project)
            capture = root / 'recording'
            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000')) as host:
                host.call('record-start', {'path': str(capture)})
                confirmed = host.call('frame', {})
                host.flush_recording()
                host.writer.queue.join()
                self.assertIsNone(host.writer.failure)
                before = recover_capture(capture)
                self.assertTrue(before['segments'])

                host.writer.stage_hook = storage_fault
                failed = host.call('frame', {})
                host.flush_recording()
                host.writer.queue.join()
                self.assertEqual(host.writer.failure.errno, ENOSPC)
                self.assertGreater(failed, confirmed)
                self.assertGreater(host.call('frame', {}), failed)
                self.assertTrue(host.last_samples[0].quality & 1)

                status = host.stop_recording()
                self.assertEqual(status['status'], 'INCOMPLETE')
                self.assertGreater(status['failed_observations'], 0)
                recovered = recover_capture(capture)
                self.assertEqual(recovered['status'], 'INCOMPLETE')
                self.assertEqual(recovered['segments'], before['segments'])
                self.assertEqual(len(recovered['scan']['orphan']), 1)
                self.assertEqual(recovered['discontinuity']['last_verified_segment'], before['segments'][-1])

                commits = []
                for name in recovered['segments']:
                    data = Mdf(str(capture / name), convert_after_read=False)
                    if 'App.Output.Commit' in data:
                        commits.extend(data.get_channel_data('App.Output.Commit'))
                self.assertIn(confirmed, commits)
                self.assertNotIn(failed, commits)
