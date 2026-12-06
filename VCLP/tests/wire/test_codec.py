from dataclasses import replace
import random
import unittest

from contracts.wire.format import Header, MAX_PAYLOAD, TimedObservation
from core.wire.codec import Receiver, Session, crc32c, decode, encode

HEADER = Header(1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 1)
SESSION = Session(1, 2, 3, 4, 5, 7)
TYPES = {65535: 9}
RECORD = (65535, 1, 2, 0x3f800000)


class WireAcceptance(unittest.TestCase):
    def test_wire_001_golden_and_max_payload(self):
        self.assertEqual(crc32c(b"123456789"), 0xe3069283)
        golden = bytes.fromhex(
            "56434c5001000100010203000400000005000000000000000600000007000000"
            "08000000000000000800010000000000ffff01020000803f"
        )
        checksum = crc32c(golden)
        golden = golden[:44] + checksum.to_bytes(4, "little") + golden[48:]
        self.assertEqual(encode(HEADER, [RECORD], TYPES), golden)
        self.assertEqual(decode(golden, SESSION, TYPES), (HEADER, (RECORD,)))
        full = encode(replace(HEADER, count=178), [RECORD] * 178, TYPES)
        self.assertEqual(len(full), 48 + MAX_PAYLOAD)
        with self.assertRaises(ValueError):
            encode(replace(HEADER, count=179), [RECORD] * 179, TYPES)

    def test_wire_002_malformed_and_seeded_inputs(self):
        packet = encode(HEADER, [RECORD], TYPES)
        for size in range(len(packet)):
            with self.assertRaises(ValueError):
                decode(packet[:size], SESSION, TYPES)
        for offset in range(len(packet)):
            broken = bytearray(packet)
            broken[offset] ^= 0x80
            with self.assertRaises(ValueError):
                decode(bytes(broken), SESSION, TYPES)
        for wrong in (replace(SESSION, boot=6), replace(SESSION, generation=5)):
            with self.assertRaisesRegex(ValueError, "session"):
                decode(packet, wrong, TYPES)
        with self.assertRaisesRegex(ValueError, "catalog type"):
            decode(encode(replace(HEADER, packet_type=2), [(65535, 1, 9, 0, 7)], TYPES),
                   SESSION, {65535: 10})
        randomizer = random.Random(42)
        for _ in range(256):
            data = randomizer.randbytes(randomizer.randrange(1474))
            with self.assertRaises(ValueError):
                decode(data, SESSION, TYPES)

    def test_wire_003_sequence_wrap_gap_and_epoch(self):
        receiver = Receiver()
        receiver.install_snapshot(SESSION, 0xfffffffe)

        def packet(sequence, epoch=7):
            return encode(replace(HEADER, sequence=sequence, epoch=epoch), [RECORD], TYPES)

        for sequence, gap in ((0xffffffff, 0), (0, 0), (2, 1)):
            self.assertEqual(receiver.accept(packet(sequence), TYPES)[2], gap)
        for sequence in (2, 1):
            with self.assertRaisesRegex(ValueError, "duplicate or reordered"):
                receiver.accept(packet(sequence), TYPES)
        with self.assertRaisesRegex(ValueError, "session"):
            receiver.accept(packet(1, epoch=8), TYPES)
        receiver.install_snapshot(replace(SESSION, epoch=8), 0)
        self.assertEqual(receiver.accept(packet(1, epoch=8), TYPES)[2], 0)
        with self.assertRaisesRegex(ValueError, "session"):
            receiver.accept(packet(3), TYPES)

    def test_wire_004_timing_semantics_design(self):
        self.assertIsNone(TimedObservation(0, None, 100, True).latency_ns)
        self.assertIsNone(TimedObservation(None, 0, None, True).latency_ns)
        self.assertIsNone(TimedObservation(0, 2, 10, False).latency_ns)
        self.assertEqual(TimedObservation(0, 2, 300, True).latency_ns, 2)
        self.assertEqual(TimedObservation(0, 2, 300, True).uncertainty_ns, 300)
