from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from bench_analysis import compare, timing, read_fifo
from can_profiles import profile, encode


class BenchAnalysisTests(unittest.TestCase):
    def test_exact_and_gap(self):
        rows = list(profile('burst-gap'))
        result = compare(rows, rows, synthetic=True)
        self.assertTrue(result['exact_multiset_match'])
        self.assertEqual(result['sequence_streams']['global']['sequence_gaps'], 3)
        self.assertEqual(result['sequence_streams']['global']['reported_lost_before'], 3)
        self.assertEqual(result['source_to_receive']['max_ns'], 500)

    def test_missing_and_corrupt_payload(self):
        rows = list(profile('long', count=8))
        received = rows[1:]
        received[0] = dict(received[0], payload='ff' * 8)
        result = compare(rows, received, synthetic=True)
        self.assertFalse(result['exact_multiset_match'])
        self.assertEqual(result['per_bus']['0']['unmatched_expected'], 1)
        self.assertEqual(result['per_bus']['1']['unmatched_expected'], 1)
        self.assertEqual(result['per_bus']['1']['unmatched_observed'], 1)

    def test_boot_epoch_sequence_wrap_and_backward(self):
        row = next(profile('long'))
        observed = [dict(row, sequence=0xffffffff), dict(row, sequence=0),
                    dict(row, sequence=0), dict(row, sequence=0xffffffff),
                    dict(row, sequence=1, epoch=1), dict(row, sequence=1, boot='01'*16)]
        stats = compare(observed, observed, synthetic=True)['sequence_streams']['global']
        for key in ('sequence_wraps', 'duplicate_sequence', 'sequence_backward_or_ambiguous',
                    'boot_changes', 'epoch_changes'):
            self.assertEqual(stats[key], 1)

    def test_external_clock_provenance(self):
        row = next(profile('long'))
        with self.assertRaisesRegex(ValueError, 'stream'):
            compare([row], [row])
        observed = dict(row, stream='rx')
        self.assertEqual(compare([row], [observed])['unknown_source_delay'], 1)
        observed['clock_compatible'] = True
        observed['source_ns'] = observed['receive_ns'] + 1
        self.assertEqual(compare([row], [observed])['invalid_source_delay'], 1)

    def test_counter_wrap_and_restart(self):
        row = dict(kind='counter', stream='timer', boot='a', epoch=0, counter_bits=8)
        rows = [dict(row, counter_ticks=250), dict(row, counter_ticks=2),
                dict(row, counter_ticks=1), dict(row, counter_ticks=0, boot='b')]
        report = timing(rows)['events']
        self.assertEqual(report['counter_wrap_candidates'], 1)
        self.assertEqual(report['counter_backward_or_ambiguous'], 1)
        self.assertEqual(report['counter_boot_changes'], 1)

    def test_scheduler_jitter(self):
        row = dict(kind='scheduler', task='user', boot='a', epoch=0, domain='d', period_ns=100)
        rows = [dict(row, release_ns=stamp) for stamp in (0, 110, 200)]
        report = timing(rows)['scheduler']['user']
        self.assertEqual(report['period']['mean_ns'], 100)
        self.assertEqual(report['period_error']['min_ns'], -10)
        self.assertEqual(report['period_error']['max_abs_ns'], 10)

    def test_store_latency_limit_and_unknown(self):
        row = dict(kind='user_store', rx_end_ns=100, local_available_ns=500100,
                   remote_available_ns=500101, local_clock_compatible=True, remote_clock_compatible=True)
        report = timing([row, dict(row, remote_clock_compatible=False), dict(row, local_available_ns=99)])
        self.assertEqual(report['rx_end_to_local']['max_ns'], 500000)
        self.assertEqual(report['rx_end_to_local']['over_limit'], 0)
        self.assertEqual(report['rx_end_to_remote']['over_limit'], 2)
        self.assertEqual(report['events']['remote_unknown'], 1)
        self.assertEqual(report['events']['local_invalid'], 1)
        self.assertEqual(report['wcet'], 'NOT_EVALUATED')

    def test_empty_and_malformed(self):
        self.assertFalse(compare([], [], synthetic=True)['exact_multiset_match'])
        row = next(profile('long'))
        with self.assertRaises(ValueError):
            compare([dict(row, bus=4)], [], synthetic=True)
        with self.assertRaises(ValueError):
            timing([dict(kind='unknown')])

    def test_raw_fifo_adapter(self):
        rows = list(profile('fd-boundary'))
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'raw.bin'
            data = b''.join(encode(row, 'raw-fifo') for row in rows)
            path.write_bytes(data)
            self.assertEqual(list(read_fifo(path)), rows)
            path.write_bytes(data[:-1])
            with self.assertRaisesRegex(ValueError, 'truncated'):
                list(read_fifo(path))
