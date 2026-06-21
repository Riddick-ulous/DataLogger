from __future__ import annotations

import sys
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = RUNTIME_ROOT.parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from can_processing.artifacts import load_can_signal_catalog
from can_processing.message_lookup import build_message_lookup
from can_processing.models import CanMessageDefinition, CanSignalDefinition
from can_processing.signal_decoder import decode_can_frame
from spi_comm.can_types import CanFrame


class CanSignalDecoderTests(unittest.TestCase):
    def test_catalog_lookup_by_can_id_extended_and_fd(self) -> None:
        catalog = load_can_signal_catalog(PROJECT_ROOT / "artefacts")
        lookup = build_message_lookup(catalog)
        message = lookup.find("can0", 0x120, False, False)
        self.assertIsNotNone(message)
        self.assertEqual(message.name, "BrakePressure")
        self.assertIsNone(lookup.find("can0", 0x999, False, False))

    def test_decode_little_endian_unsigned_with_factor_offset(self) -> None:
        message = CanMessageDefinition(
            network="can0",
            name="BrakePressure",
            can_id=0x120,
            extended=False,
            fd_format=False,
            dlc=8,
            rx_observable=True,
            tx_capable=False,
            signals=[
                CanSignalDefinition(
                    network="can0",
                    message="BrakePressure",
                    signal="BrakePressureFront",
                    parameter="pBrakeFront",
                    start_bit=0,
                    bit_length=16,
                    byte_order="little_endian",
                    signed=False,
                    factor=0.01,
                    offset=0.0,
                    minimum=0.0,
                    maximum=200.0,
                    unit="bar",
                )
            ],
        )
        frame = CanFrame(can_id=0x120, data=bytes([0x10, 0x27, 0, 0, 0, 0, 0, 0]))
        decoded = decode_can_frame(frame, message, timestamp=123.0)
        self.assertEqual(len(decoded), 1)
        self.assertAlmostEqual(decoded[0].value or 0.0, 100.0, places=3)
        self.assertTrue(decoded[0].valid)

    def test_decode_little_endian_signed(self) -> None:
        message = CanMessageDefinition(
            network="can0",
            name="SignedMsg",
            can_id=0x200,
            extended=False,
            fd_format=False,
            dlc=8,
            rx_observable=True,
            tx_capable=False,
            signals=[
                CanSignalDefinition(
                    network="can0",
                    message="SignedMsg",
                    signal="SignedValue",
                    parameter="signedValue",
                    start_bit=0,
                    bit_length=16,
                    byte_order="little_endian",
                    signed=True,
                    factor=1.0,
                    offset=0.0,
                )
            ],
        )
        frame = CanFrame(can_id=0x200, data=bytes([0x9C, 0xFF, 0, 0, 0, 0, 0, 0]))
        decoded = decode_can_frame(frame, message, timestamp=123.0)
        self.assertEqual(decoded[0].value, -100.0)

    def test_short_payload_marks_signal_invalid(self) -> None:
        message = CanMessageDefinition(
            network="can0",
            name="ShortMsg",
            can_id=0x201,
            extended=False,
            fd_format=False,
            dlc=8,
            rx_observable=True,
            tx_capable=False,
            signals=[
                CanSignalDefinition(
                    network="can0",
                    message="ShortMsg",
                    signal="Value",
                    parameter="value",
                    start_bit=32,
                    bit_length=16,
                    byte_order="little_endian",
                    signed=False,
                    factor=1.0,
                    offset=0.0,
                )
            ],
        )
        frame = CanFrame(can_id=0x201, data=b"\x01\x02")
        decoded = decode_can_frame(frame, message, timestamp=123.0)
        self.assertFalse(decoded[0].valid)
        self.assertTrue(decoded[0].decode_error)

    def test_can_fd_payload_over_8_bytes_decodes(self) -> None:
        message = CanMessageDefinition(
            network="can0",
            name="FdMsg",
            can_id=0x121,
            extended=False,
            fd_format=True,
            dlc=10,
            rx_observable=True,
            tx_capable=False,
            signals=[
                CanSignalDefinition(
                    network="can0",
                    message="FdMsg",
                    signal="FdValue",
                    parameter="fdValue",
                    start_bit=64,
                    bit_length=16,
                    byte_order="little_endian",
                    signed=False,
                    factor=1.0,
                    offset=0.0,
                )
            ],
        )
        payload = bytes([0, 1, 2, 3, 4, 5, 6, 7, 0x34, 0x12, 0, 0, 0, 0, 0, 0])
        frame = CanFrame(can_id=0x121, data=payload, fd_format=True, brs=True)
        decoded = decode_can_frame(frame, message, timestamp=123.0)
        self.assertEqual(decoded[0].value, 0x1234)


if __name__ == "__main__":
    unittest.main()
