from hashlib import sha256
from itertools import islice
import json
import unittest
from can_profiles import profile, encode, summary
from can_fixture import ROW


class CanProfilesTests(unittest.TestCase):
    def test_basic_and_four_bus(self):
        basic = list(profile('basic'))
        self.assertEqual([r['dlc'] for r in basic], [0, 8, 9, 15])
        rows = list(profile('four-bus'))
        self.assertEqual(len(rows), 584)
        for bus in range(4):
            modes = {(r['dlc'], r['flags'] & 29) for r in rows if r['bus'] == bus}
            self.assertEqual(len(modes), 146)

    def test_fd_boundaries(self):
        rows = list(profile('fd-boundary'))
        for bus in range(4):
            self.assertEqual({r['dlc'] for r in rows if r['bus'] == bus}, set(range(16)))
        self.assertEqual(len(bytes.fromhex(rows[-1]['payload'])), 64)

    def test_burst_and_gap(self):
        rows = list(profile('burst-gap'))
        self.assertEqual(len({r['source_ns'] for r in rows[:16]}), 1)
        self.assertEqual(rows[16]['sequence'] - rows[15]['sequence'], 4)
        self.assertEqual(summary(rows)['injected_sequence_gap'], 3)

    def test_streaming_and_deterministic(self):
        first = list(islice(profile('long', count=2**31), 10))
        self.assertEqual(first, list(profile('long', count=10)))
        self.assertNotEqual(first, list(profile('long', seed=43, count=10)))

    def test_existing_adapters(self):
        row = next(profile('basic'))
        fields = ROW.unpack(encode(row, 'raw-fifo'))
        self.assertEqual(fields[:5], (row['id'], row['source_ns'], row['receive_ns'], row['sequence'], 0))
        self.assertEqual(fields[6:11], (row['bus'], 0, row['dlc'], row['flags'], 1))
        cli = json.loads(encode(row, 'cli-jsonl'))
        self.assertEqual(cli['command'], 'can-frame')
        self.assertNotIn('source_ns', cli)

    def test_summary_hash(self):
        rows = list(profile('four-bus'))
        result = summary(rows)
        self.assertEqual(result['expected_per_bus'], dict.fromkeys(range(4), 146))
        self.assertEqual(result['expected_jsonl_sha256'], sha256(b''.join(encode(r, 'expected-jsonl') for r in rows)).hexdigest())
        self.assertEqual(result['physical_timing'], 'NOT_RUN')

    def test_invalid_inputs(self):
        for name, count in (('invalid', 1), ('long', 0), ('long', True), ('long', 2**32)):
            with self.subTest(name=name, count=count), self.assertRaises(ValueError):
                next(profile(name, count=count))
