from __future__ import annotations

import sys
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = RUNTIME_ROOT.parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from can_processing.artifacts import load_can_artifact_bundle
from can_processing.dbc_rx_simulator import DbcRxSimulator


class CanDbcRxSimulatorTests(unittest.TestCase):
    def test_disabled_simulator_emits_no_frames(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        simulator = DbcRxSimulator(bundle["signal_catalog"], bundle["can_config"], clock=lambda: 1.0)
        self.assertEqual(simulator.step(1.0), [])

    def test_counter_ramp_and_random_are_deterministic(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        config = {
            "can": {
                **bundle["can_config"]["can"],
                "simulation": {
                    "enabled": True,
                    "profile": "dbc_rx_sim",
                    "default_period_ms": 100,
                    "random_seed": 1234,
                    "messages": [
                        {
                            "network": "can0",
                            "message": "BrakePressure",
                            "enabled": True,
                            "period_ms": 100,
                            "signals": [
                                {"signal": "BrakePressureFront", "mode": "ramp", "min": 0.0, "max": 2.0, "step": 1.0},
                                {"signal": "BrakePressureRear", "mode": "counter", "start": 10.0, "step": 1.0},
                            ],
                        }
                    ],
                },
            }
        }
        simulator = DbcRxSimulator(bundle["signal_catalog"], config, clock=lambda: 0.0)
        first = simulator.step(0.0)
        second = simulator.step(0.1)
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)
        self.assertEqual(first[0].can_id, 0x120)
        self.assertNotEqual(first[0].data.hex(), second[0].data.hex())


if __name__ == "__main__":
    unittest.main()
