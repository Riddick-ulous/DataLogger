from pathlib import Path
import unittest

from core.can.dbc_rx import compile_route, compile_rx_signal
from core.can.dbc_tx import compile_tx

SOURCE = (Path(__file__).parent / 'dbc/mixed.dbc').read_text(encoding='ascii')


class DbcFixtureTests(unittest.TestCase):
    def test_rx_standard_mux_and_scalar(self):
        for name, expected in (('Intel', (8, 12, False, True, 0.25, 10, 'm1')),
                               ('Motorola', (15, 12, True, False, 0.5, -20, 'm2'))):
            ident, mux, field = compile_route(SOURCE, 'Mixed', name)
            self.assertEqual(ident, 0x123)
            self.assertEqual((mux.start, mux.width, mux.role), (0, 4, 'M'))
            self.assertEqual((field.start, field.width, field.motorola, field.signed,
                              field.factor, field.offset, field.role), expected)
        self.assertIsNone(compile_route(SOURCE, 'Mixed', 'Shared')[1])

    def test_tx_intel_signed_bounds_and_offset(self):
        tx = compile_tx(SOURCE, 'Mixed')
        for value, expected in ((-502, '0100080001000000'), (521.75, '01ff070001000000'),
                                (9.75, '01ff0f0001000000')):
            frame = tx.encode(dict(Mux=1, Intel=value, Shared=3))
            self.assertEqual(frame.payload.hex(), expected)
            self.assertEqual((frame.identifier, frame.dlc, frame.fd), (0x123, 8, False))

    def test_tx_motorola_unsigned_boundaries(self):
        tx = compile_tx(SOURCE, 'Mixed')
        for value, expected in ((-20, '0200000001000000'), (2027.5, '02fff00001000000'),
                                (125.5, '0212300001000000')):
            self.assertEqual(tx.encode(dict(Mux=2, Motorola=value, Shared=3)).payload.hex(), expected)

    def test_extended_fd_last_byte(self):
        tx = compile_tx(SOURCE, 'ExtendedFD', fd=True, brs=True)
        frame = tx.encode(dict(Tail=0xabcd, Signed=1.5))
        self.assertEqual((frame.identifier, frame.extended, frame.fd, frame.brs, frame.dlc),
                         (0x123, True, True, True, 15))
        self.assertEqual(frame.payload, b'\xff\xff' + bytes(60) + b'\xcd\xab')
        rx, selector, tail = compile_rx_signal(SOURCE, 'ExtendedFD', 'Tail', fd=True)
        self.assertEqual((rx.identifier, rx.extended, rx.fd, rx.dlc), (0x123, True, True, 15))
        self.assertIsNone(selector)
        self.assertEqual((tail.start, tail.width), (496, 16))
        with self.assertRaisesRegex(ValueError, 'standard DLC8'):
            compile_route(SOURCE, 'ExtendedFD', 'Tail')
        with self.assertRaisesRegex(ValueError, 'admitted DLC'):
            compile_tx(SOURCE, 'ExtendedFD')

    def test_invalid_mux_values_and_quantization(self):
        tx = compile_tx(SOURCE, 'Mixed')
        for values in (dict(Mux=1, Motorola=0, Shared=3), dict(Mux=1, Intel=9.8, Shared=3),
                       dict(Mux=1, Intel=-503, Shared=3), dict(Mux=2, Motorola=True, Shared=3),
                       dict(Mux=2, Motorola=float('nan'), Shared=3), dict(Intel=10, Shared=3)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                tx.encode(values)

    def test_invalid_definitions(self):
        for old, new, error in (('8|12@1-', '60|12@1-', 'payload boundary'),
                                ('(0.25,10)', '(0,10)', 'Noninvertible'),
                                ('Motorola m2', 'Motorola m1', 'Overlapping'),
                                ('Intel m1', 'Intel m16', 'Unadmitted'),
                                ('[-502|521.75]', '[10|0]', 'Inverted'),
                                ('Mux M : 0|4@1+', 'Mux M : 0|4@1-', 'multiplexer')):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, error):
                compile_tx(SOURCE.replace(old, new), 'Mixed')

    def test_noncanonical_fd_length(self):
        source = 'BO_ 291 Bad: 10 ECU\n SG_ Value : 0|8@1+ (1,0) [0|255] "" ECU\n'
        with self.assertRaisesRegex(ValueError, 'admitted DLC'):
            compile_tx(source, 'Bad', fd=True)
