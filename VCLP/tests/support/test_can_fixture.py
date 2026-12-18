import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

from can_fixture import cli_jsonl, frames, raw_fifo


class CanFixtureTests(unittest.TestCase):
    def test_dlc_and_flag_matrix(self):
        rows = list(frames())
        self.assertEqual(len(rows), 146)
        self.assertEqual({bus for _, bus, _, _ in rows}, {0, 1, 2, 3})
        self.assertEqual({(f.dlc, f.extended, flags & 28) for _, _, f, flags in rows},
                         {(d, e, 0) for d in range(9) for e in (False, True)} |
                         {(d, e, flag) for d in range(16) for e in (False, True)
                          for flag in (4, 12, 20, 28)})
        self.assertEqual({f.identifier for _, _, f, _ in rows}, {0, 0x7ff, 0x1fffffff})

    def test_raw_matches_authoritative_offsets(self):
        data = raw_fifo()
        rows = list(frames())
        self.assertEqual(len(data), 117 * len(rows))
        def number(row, begin, end):
            return int.from_bytes(row[begin:end], 'little')
        for i, bus, frame, flags in rows:
            row = data[i * 117:(i + 1) * 117]
            self.assertEqual(number(row, 0, 4), frame.identifier)
            self.assertEqual(number(row, 4, 12), 1_000_000 + (i // 4) * 100_000)
            self.assertEqual(number(row, 12, 20) - number(row, 4, 12), 500)
            self.assertEqual(number(row, 20, 24), i + 1 + (3 if i >= 20 else 0))
            self.assertEqual(number(row, 24, 28), 0)
            self.assertEqual(row[28:44], data[28:44])
            self.assertEqual(tuple(row[44:49]), (bus, len(frame.payload), frame.dlc, flags, 1))
            self.assertEqual(row[49:113], frame.payload.ljust(64, b'\0'))
            self.assertEqual(number(row, 113, 117), 3 if i == 20 else 0)

    def test_cli_contract(self):
        entries = [json.loads(line) for line in cli_jsonl().splitlines()]
        for entry, (_, bus, frame, flags) in zip(entries, frames(), strict=True):
            self.assertEqual(entry, dict(command='can-frame', bus=bus, id=frame.identifier,
                                         dlc=frame.dlc, flags=flags, payload=frame.payload.hex()))

    def test_seed_reproducibility(self):
        for function in (raw_fifo, cli_jsonl):
            self.assertEqual(function(42), function(42))
            self.assertNotEqual(function(42), function(43))

    def test_invalid_seed(self):
        for value in (True, -1, 2**32, 1.5, '42'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                raw_fifo(value)

    def test_cli_subprocess(self):
        path = Path(__file__).with_name('can_fixture.py')
        for name, function in (('raw-fifo', raw_fifo), ('cli-jsonl', cli_jsonl)):
            result = subprocess.run([sys.executable, str(path), '--format', name],
                                    capture_output=True, check=True)
            self.assertEqual(result.stdout, function())

    def test_golden_hashes(self):
        self.assertEqual(hashlib.sha256(raw_fifo()).hexdigest(), '830e6525068e1e17fa2ea8bce22bc3cbbad1fa801ff40716984cf47b5333593f')
        self.assertEqual(hashlib.sha256(cli_jsonl()).hexdigest(), '5184853a34c98c42ba8dc5accefbb3a38d796d42d285036f29faba3f7bfdf15e')
