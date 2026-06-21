from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from can_processing.models import DecodedCanSignal
from can_processing.parameter_store import CanParameterStore


class CanParameterStoreTests(unittest.TestCase):
    def test_update_and_get_valid_value(self) -> None:
        store = CanParameterStore(default_timeout_ms=500)
        store.update(
            DecodedCanSignal(
                parameter="pBrakeFront",
                value=88.5,
                unit="bar",
                valid=True,
                source="stm32_can",
                timestamp=time.time(),
                raw_can_id=0x120,
                raw_message_name="BrakePressure",
                raw_signal_name="BrakePressureFront",
            )
        )
        entry = store.get("pBrakeFront")
        assert entry is not None
        self.assertEqual(entry.value, 88.5)
        self.assertEqual(entry.source, "stm32_can")
        self.assertTrue(entry.valid)

    def test_timeout_mark_invalid_policy(self) -> None:
        store = CanParameterStore(default_timeout_ms=10, missing_value_policy="mark_invalid")
        store.update(
            DecodedCanSignal(
                parameter="pBrakeFront",
                value=42.0,
                unit="bar",
                valid=True,
                source="stm32_can",
                timestamp=time.time() - 1.0,
                raw_can_id=0x120,
                raw_message_name="BrakePressure",
                raw_signal_name="BrakePressureFront",
            )
        )
        entry = store.get("pBrakeFront", now=time.time())
        assert entry is not None
        self.assertFalse(entry.valid)
        self.assertEqual(entry.quality, "timeout")

    def test_timeout_keep_last_policy(self) -> None:
        store = CanParameterStore(default_timeout_ms=10, missing_value_policy="keep_last")
        store.update(
            DecodedCanSignal(
                parameter="pBrakeFront",
                value=42.0,
                unit="bar",
                valid=True,
                source="stm32_can",
                timestamp=time.time() - 1.0,
                raw_can_id=0x120,
                raw_message_name="BrakePressure",
                raw_signal_name="BrakePressureFront",
            )
        )
        entry = store.get("pBrakeFront", now=time.time())
        assert entry is not None
        self.assertTrue(entry.valid)
        self.assertEqual(entry.quality, "stale")

    def test_live_values_include_quality_and_source(self) -> None:
        store = CanParameterStore()
        store.update(
            DecodedCanSignal(
                parameter="pBrakeRear",
                value=12.3,
                unit="bar",
                valid=True,
                source="stm32_can",
                timestamp=time.time(),
                raw_can_id=0x120,
                raw_message_name="BrakePressure",
                raw_signal_name="BrakePressureRear",
            )
        )
        live = store.get_live_values(["pBrakeRear"])
        self.assertEqual(live["pBrakeRear"]["source"], "stm32_can")
        self.assertIn("valid", live["pBrakeRear"])


if __name__ == "__main__":
    unittest.main()
