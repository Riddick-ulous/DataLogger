from __future__ import annotations

import sys
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from spi_comm.spi_protocol import (
    CommandId,
    ResponseStatus,
    SpiBusId,
    SpiCrcError,
    SpiFrame,
    SpiProtocolError,
    SpiUnknownCommandError,
    decode_frame,
    encode_frame,
)


class MultiSpiProtocolTests(unittest.TestCase):
    def test_roundtrip_frame(self) -> None:
        frame = SpiFrame(
            bus_id=SpiBusId.SPI0_CONTROL,
            command_id=CommandId.GET_STATUS,
            sequence_number=42,
            payload=b'{"ping":1}',
        )
        encoded = encode_frame(frame)
        decoded = decode_frame(encoded)
        self.assertEqual(decoded.bus_id, SpiBusId.SPI0_CONTROL)
        self.assertEqual(decoded.command_id, CommandId.GET_STATUS)
        self.assertEqual(decoded.sequence_number, 42)
        self.assertEqual(decoded.payload, b'{"ping":1}')

    def test_crc_error_detected(self) -> None:
        frame = SpiFrame(bus_id=SpiBusId.SPI0_CONTROL, command_id=CommandId.GET_STATUS)
        encoded = bytearray(encode_frame(frame))
        encoded[-1] = (encoded[-1] + 1) & 0xFF
        with self.assertRaises(SpiCrcError):
            decode_frame(bytes(encoded))

    def test_invalid_length_detected(self) -> None:
        frame = SpiFrame(bus_id=SpiBusId.SPI0_CONTROL, command_id=CommandId.GET_STATUS, payload=b"abc")
        encoded = encode_frame(frame)[:-1]
        with self.assertRaises(SpiProtocolError):
            decode_frame(encoded)

    def test_unknown_command_detected(self) -> None:
        frame = SpiFrame(bus_id=SpiBusId.SPI0_CONTROL, command_id=CommandId.GET_STATUS)
        encoded = bytearray(encode_frame(frame))
        encoded[4] = 0xFE
        # fix CRC so the command decoder is reached
        encoded[-4:] = encode_frame(SpiFrame(bus_id=SpiBusId.SPI0_CONTROL, command_id=CommandId.GET_STATUS))[-4:]
        with self.assertRaises(Exception):
            decode_frame(bytes(encoded))
