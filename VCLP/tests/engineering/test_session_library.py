from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engineering.sysinspect.offline import analyse_range, channels, range_samples
from engineering.sysinspect.session_recording import SessionRecording
from engineering.ui.time_window import TimeWindow
from services.mdf.committed import Observation, write_committed
from services.mdf.session_probe import commit_segment
from services.session.library import discover


class SessionLibraryTest(unittest.TestCase):
    def test_exact_segment_join_epoch_boundary_and_corrupt_gap(self):
        from fractions import Fraction
        import mdfreader

        with TemporaryDirectory() as folder:
            root = Path(folder) / 'session'
            raw = 2 ** 60
            def record(number, epoch):
                row = Observation(bytes(16), 1, 0, 9, 1, number, number, 100 + (number - 1) // 2, 1,
                                  0, 1, raw + number, 20, number, epoch, 1, 7)
                return commit_segment(root, number, lambda path: write_committed(path, [row], {1: 'Signal'}))
            one, two, three, four = (record(i, int(i == 3)) for i in range(1, 5))
            session = SessionRecording(root)
            combined, separated = (track for track in channels(session) if track.name == 'Signal')
            window = TimeWindow(0, 1)
            points = list(range_samples(session, combined, 0, 1))
            independent = [int(mdfreader.Mdf(str(path)).get_channel_data('Signal')[0])
                           for path in (one, two, four)]
            self.assertEqual([point.value for point in points], independent)
            self.assertEqual([point.stamp for point in points], [Fraction(ns, 10**9) for ns in (100, 100, 101)])
            self.assertEqual(analyse_range(session, [combined], window)[combined]['count'], 3)
            self.assertEqual(len(list(range_samples(session, separated, 0, 1))), 1)
            self.assertTrue(points[-1].break_before)
            self.assertEqual([point.quality for point in points], [1, 1, 1])
            from engineering.sysinspect.export import export_csv
            import csv
            destination = root.parent / 'samples.csv'
            self.assertEqual(export_csv(session, [combined], window, destination), len(points))
            with destination.open(newline='') as stream:
                exported = list(csv.DictReader(stream))
            self.assertEqual([int(item['value']) for item in exported], independent)
            self.assertEqual([Fraction(int(item['seconds_numerator']), int(item['seconds_denominator']))
                              for item in exported], [point.stamp for point in points])
            two.write_bytes(b'corrupt')
            corrupt = SessionRecording(root)
            self.assertEqual(corrupt.session.identity, session.session.identity)
            self.assertEqual(corrupt.session.scan['checksum_mismatch'], [two.name])
            self.assertEqual(corrupt.session.status, 'INCOMPLETE')
            self.assertEqual(len(list(discover(root.parent))), 1)

    def test_reads_reported_active_cell_provenance(self):
        from struct import pack
        with TemporaryDirectory() as folder:
            root = Path(folder)
            revision = bytes.fromhex('ab' * 32)
            payload = pack('<32s5d6I', revision, 2., 3., .25, .75, 4., 0, 1, 2, 3, 16, 5)
            commit_segment(root, 0, lambda path: write_committed(
                path, (), {}, lookups=((1000, 12, 9, 0, 37, payload),)))
            record, = SessionRecording(root).lookup_records()
            self.assertEqual((record['revision'], record['release'], record['ordinal']), (revision.hex(), 37, 9))
            self.assertEqual((record['cells'], record['weights']), ([0, 1, 2, 3], [.25, .75]))
            self.assertEqual(record['interpolation'], 'application-reported')
