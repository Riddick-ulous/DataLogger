from __future__ import annotations

import sys
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from can_processing.models import CanMessageDefinition, CanSignalDefinition
from can_processing.signal_encoder import CanSignalEncodeError, build_message_frame, build_message_payload


class CanSignalEncoderTests(unittest.TestCase):
    def test_encode_little_endian_unsigned_factor_offset(self) -> None:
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
                )
            ],
        )
        payload = build_message_payload(message, {"BrakePressureFront": 100.0})
        self.assertEqual(payload[:2], bytes([0x10, 0x27]))

    def test_encode_little_endian_signed(self) -> None:
        message = CanMessageDefinition(
            network="can0",
            name="SignedMsg",
            can_id=0x200,
            extended=False,
            fd_format=False,
            dlc=8,
            rx_observable=False,
            tx_capable=True,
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
        payload = build_message_payload(message, {"SignedValue": -100.0})
        self.assertEqual(payload[:2], bytes([0x9C, 0xFF]))

    def test_out_of_range_and_unencodable_raise(self) -> None:
        message = CanMessageDefinition(
            network="can0",
            name="Mode",
            can_id=0x700,
            extended=False,
            fd_format=False,
            dlc=8,
            rx_observable=False,
            tx_capable=True,
            signals=[
                CanSignalDefinition(
                    network="can0",
                    message="Mode",
                    signal="ECU_Mode",
                    parameter="ECU_Mode",
                    start_bit=0,
                    bit_length=2,
                    byte_order="little_endian",
                    signed=False,
                    factor=1.0,
                    offset=0.0,
                    minimum=0.0,
                    maximum=3.0,
                )
            ],
        )
        with self.assertRaises(CanSignalEncodeError):
            build_message_payload(message, {"ECU_Mode": 4.0})
        with self.assertRaises(CanSignalEncodeError):
            build_message_payload(message, {"ECU_Mode": -1.0})

    def test_can_fd_payload_over_8_bytes(self) -> None:
        message = CanMessageDefinition(
            network="can0",
            name="FdMsg",
            can_id=0x121,
            extended=False,
            fd_format=True,
            dlc=10,
            rx_observable=False,
            tx_capable=True,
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
        frame = build_message_frame(message, {"FdValue": 0x1234})
        self.assertTrue(frame.fd_format)
        self.assertEqual(frame.data[8:10], bytes([0x34, 0x12]))


if __name__ == "__main__":
    unittest.main()
