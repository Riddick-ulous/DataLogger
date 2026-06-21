from __future__ import annotations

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
from spi_comm.can_types import CanFrame
from spi_comm.manager import create_spi_comm_manager


class CanPhase5E2ETests(unittest.TestCase):
    def test_rx_simulation_updates_parameter_store_and_tx_signal_hits_eventlog(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        modified_bundle = {
            **bundle,
            "can_config": {
                "can": {
                    **bundle["can_config"]["can"],
                    "simulation": {
                        "enabled": True,
                        "profile": "dbc_rx_sim",
                        "default_period_ms": 50,
                        "random_seed": 1234,
                        "messages": [
                            {
                                "network": "can0",
                                "message": "BrakePressure",
                                "enabled": True,
                                "period_ms": 50,
                                "signals": [
                                    {"signal": "BrakePressureFront", "mode": "constant", "value": 100.0},
                                    {"signal": "BrakePressureRear", "mode": "constant", "value": 50.0},
                                ],
                            }
                        ],
                    },
                }
            },
        }
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            manager = create_spi_comm_manager(
                simulation_mode=True,
                timeout_s=0.5,
                heartbeat_interval_s=0.05,
                boot_timeout_s=0.5,
                device_root=Path(tmp),
                telemetry_enabled=False,
                can_config={"enabled": True, "channel": "can0"},
                can_artifacts=modified_bundle,
            )
            try:
                manager.start()
                deadline = time.time() + 2.0
                parameter = None
                while time.time() < deadline:
                    snapshot = manager.status_snapshot()
                    parameter = (((snapshot.get("can_runtime") or {}).get("parameters") or {}).get("pBrakeFront"))
                    if parameter and parameter.get("valid"):
                        break
                    time.sleep(0.05)
                self.assertIsNotNone(parameter)
                self.assertEqual(parameter["source"], "stm32_can")
                self.assertTrue(parameter["valid"])

                tx_result = manager.can_set_signal("can0", "ECU_Control", "ECU_Mode", 2.0)
                self.assertTrue(tx_result["ok"])
                self.assertEqual(tx_result["can_id"], 0x700)
                self.assertTrue(tx_result["tx_allowed"])

                events = manager.can_events(limit=20)
                self.assertTrue(any(event.get("direction") == "rpi_to_stm" and event.get("status") == "tx_allowed" for event in events))
                self.assertTrue(any(event.get("direction") == "stm_to_bus" and event.get("can_id") == 0x700 for event in events))
            finally:
                manager.close()

    def test_tx_rejected_by_routing_is_logged(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            manager = create_spi_comm_manager(
                simulation_mode=True,
                timeout_s=0.5,
                heartbeat_interval_s=0.05,
                boot_timeout_s=0.5,
                device_root=Path(tmp),
                telemetry_enabled=False,
                can_config={"enabled": True, "channel": "can0"},
                can_artifacts=bundle,
            )
            try:
                manager.start()
                result = manager.send_can_tx_frame(CanFrame(can_id=0x701, data=b"\x01"))
                self.fail(f"expected routing rejection, got {result}")
            except Exception:
                events = manager.can_events(limit=20)
                self.assertTrue(any(event.get("status") == "tx_rejected" for event in events))
            finally:
                manager.close()


if __name__ == "__main__":
    unittest.main()
