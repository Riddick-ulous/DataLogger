from __future__ import annotations

import sys
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = RUNTIME_ROOT.parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from can_processing.artifacts import load_can_artifact_bundle
from can_processing.tx_control import CanTxControl, CanTxControlError


class CanTxControlTests(unittest.TestCase):
    def test_tx_control_allows_configured_signal_and_sends_frame(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        sent = []

        def sender(frame):
            sent.append(frame)
            return {"accepted": 1}

        control = CanTxControl(sender, bundle["signal_catalog"], bundle["can_config"], clock=lambda: 1.0)
        result = control.set_can_signal("can0", "ECU_Control", "ECU_Mode", 2.0)
        self.assertTrue(result["ok"])
        self.assertEqual(result["can_id"], 0x700)
        self.assertEqual(result["data_hex"][:2], "02")
        self.assertEqual(len(sent), 1)

    def test_tx_control_rejects_disabled_or_rate_limited_signal(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        disabled_config = {
            "can": {
                **bundle["can_config"]["can"],
                "tx_enable": [],
            }
        }
        control = CanTxControl(lambda frame: {"accepted": 1}, bundle["signal_catalog"], disabled_config, clock=lambda: 1.0)
        with self.assertRaises(CanTxControlError):
            control.set_can_signal("can0", "ECU_Control", "ECU_Mode", 2.0)

        times = iter([1.0, 1.05])
        control = CanTxControl(lambda frame: {"accepted": 1}, bundle["signal_catalog"], bundle["can_config"], clock=lambda: next(times))
        control.set_can_signal("can0", "ECU_Control", "ECU_Mode", 2.0)
        with self.assertRaises(CanTxControlError):
            control.set_can_signal("can0", "ECU_Control", "ECU_Mode", 3.0)


if __name__ == "__main__":
    unittest.main()
