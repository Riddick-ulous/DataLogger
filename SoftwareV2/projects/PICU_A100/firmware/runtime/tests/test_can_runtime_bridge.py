from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = RUNTIME_ROOT.parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from can_processing.artifacts import load_can_artifact_bundle
from can_processing.runtime_bridge import CanRuntimeBridge
from logger_core.metrics import configure_can_state_file, get_can_parameter_state, resolve_param_value
from spi_comm.can_types import CanFrame
from spi_comm.factory import create_spi_comm_context


class _FakeDataClient:
    def __init__(self, frames: list[dict]):
        self.frames = frames

    def read_can_rx_batch(self, batch_size: int = 16) -> dict:
        frames = self.frames[:batch_size]
        self.frames = self.frames[batch_size:]
        return {"frames": frames}


class CanRuntimeBridgeTests(unittest.TestCase):
    def test_bridge_decodes_frames_and_updates_counters(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        frame = CanFrame(can_id=0x120, data=bytes([0x10, 0x27, 0x58, 0x1B, 0, 0, 0, 0]))
        bridge = CanRuntimeBridge(
            _FakeDataClient([frame.to_dict()]),
            bundle["signal_catalog"],
            bundle["can_config"],
        )
        snapshot = bridge.process_once(batch_size=4)
        self.assertEqual(snapshot["frames_received"], 1)
        self.assertEqual(snapshot["frames_decoded"], 1)
        self.assertEqual(snapshot["signals_updated"], 2)
        self.assertIn("pBrakeFront", snapshot["parameters"])

    def test_unknown_frame_increments_counter_without_crash(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        frame = CanFrame(can_id=0x555, data=b"\x01\x02")
        bridge = CanRuntimeBridge(
            _FakeDataClient([frame.to_dict()]),
            bundle["signal_catalog"],
            bundle["can_config"],
        )
        snapshot = bridge.process_once(batch_size=4)
        self.assertEqual(snapshot["unknown_frames"], 1)

    def test_integration_with_simulator_and_metrics_provider(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            state_path = Path(tmp) / "stm_can_parameters.json"
            context = create_spi_comm_context(simulation_mode=True, timeout_s=0.5, can_config={"allow_can_fd": True})
            try:
                context.simulator.inject_can_rx_frame(CanFrame(can_id=0x120, data=bytes([0x10, 0x27, 0x58, 0x1B, 0, 0, 0, 0])))
                bridge = CanRuntimeBridge(
                    context.data,
                    bundle["signal_catalog"],
                    bundle["can_config"],
                    state_path=state_path,
                )
                bridge.process_once(batch_size=4)
                payload = json.loads(state_path.read_text(encoding="utf-8"))
                self.assertIn("pBrakeFront", payload["parameters"])
                configure_can_state_file(state_path)
                value = resolve_param_value(
                    {"name": "pBrakeFront", "producer_source": "stm32_can", "default": 0.0},
                    {"sample_index": 0},
                    {},
                    0,
                )
                self.assertAlmostEqual(value, 100.0, places=3)
            finally:
                context.close()

    def test_metrics_reader_applies_timeout_policy_to_persisted_can_state(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            state_path = Path(tmp) / "stm_can_parameters.json"
            state_path.write_text(
                json.dumps(
                    {
                        "meta": {
                            "default_timeout_ms": 10,
                            "missing_value_policy": "mark_invalid",
                            "invalid_value_policy": "mark_invalid",
                        },
                        "parameters": {
                            "pBrakeFront": {
                                "parameter": "pBrakeFront",
                                "value": 123.0,
                                "unit": "bar",
                                "source": "stm32_can",
                                "valid": True,
                                "quality": "valid",
                                "last_update": time.time() - 10.0,
                                "age_ms": 0,
                                "raw_can_id": 0x120,
                                "raw_message_name": "BrakePressure",
                                "raw_signal_name": "BrakePressureFront",
                                "timeout_ms": 10,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            configure_can_state_file(state_path)
            state = get_can_parameter_state("pBrakeFront")
            self.assertIsNotNone(state)
            self.assertFalse(state["valid"])
            self.assertEqual(state["quality"], "timeout")
            value = resolve_param_value(
                {"name": "pBrakeFront", "producer_source": "stm32_can", "default": 0.0},
                {"sample_index": 0},
                {},
                0,
            )
            self.assertEqual(value, 0.0)


if __name__ == "__main__":
    unittest.main()
