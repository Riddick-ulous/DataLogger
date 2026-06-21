from __future__ import annotations

import sys
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from can_processing.message_lookup import CanMessageLookup
from can_processing.models import CanMessageDefinition, CanSignalDefinition
from can_processing.tx_message_state import CanTxMessageState, CanTxStateError


class CanTxMessageStateTests(unittest.TestCase):
    def _lookup(self) -> CanMessageLookup:
        return CanMessageLookup(
            [
                CanMessageDefinition(
                    network="can0",
                    name="ECU_Control",
                    can_id=0x700,
                    extended=False,
                    fd_format=False,
                    dlc=8,
                    rx_observable=False,
                    tx_capable=True,
                    signals=[
                        CanSignalDefinition(
                            network="can0",
                            message="ECU_Control",
                            signal="ECU_Mode",
                            parameter="ECU_Mode",
                            start_bit=0,
                            bit_length=8,
                            byte_order="little_endian",
                            signed=False,
                            factor=1.0,
                            offset=0.0,
                        ),
                        CanSignalDefinition(
                            network="can0",
                            message="ECU_Control",
                            signal="EnableFlag",
                            parameter="EnableFlag",
                            start_bit=8,
                            bit_length=8,
                            byte_order="little_endian",
                            signed=False,
                            factor=1.0,
                            offset=0.0,
                            default_value=0.0,
                        ),
                    ],
                )
            ]
        )

    def test_defaults_and_keep_last_build_frame(self) -> None:
        state = CanTxMessageState(
            self._lookup(),
            [{"network": "can0", "message": "ECU_Control", "signal": "EnableFlag", "value": 1}],
        )
        state.set_signal("can0", "ECU_Control", "ECU_Mode", 2.0)
        frame = state.build_frame("can0", "ECU_Control")
        self.assertEqual(frame.can_id, 0x700)
        self.assertEqual(frame.data[0], 2)
        self.assertEqual(frame.data[1], 1)

        state.set_signal("can0", "ECU_Control", "ECU_Mode", 3.0)
        frame = state.build_frame("can0", "ECU_Control")
        self.assertEqual(frame.data[0], 3)
        self.assertEqual(frame.data[1], 1)

    def test_missing_defaults_raise(self) -> None:
        state = CanTxMessageState(self._lookup(), [])
        with self.assertRaises(CanTxStateError):
            state.build_frame("can0", "ECU_Control")


if __name__ == "__main__":
    unittest.main()
