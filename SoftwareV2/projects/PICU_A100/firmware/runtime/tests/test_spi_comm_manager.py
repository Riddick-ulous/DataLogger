from __future__ import annotations

import json
import sys
import time
import tempfile
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = RUNTIME_ROOT.parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from spi_comm.config_artifacts import load_stm_io_config
from spi_comm.manager import create_spi_comm_manager
from network_receiver import DeviceContext
from logger_core.metrics import configure_telemetry_state_file, resolve_param_value


class SpiCommManagerTests(unittest.TestCase):
    def _write_hardconfig(self, device_root: Path) -> None:
        state = device_root / "state"
        state.mkdir(parents=True, exist_ok=True)
        (state / "hardconfig.toml").write_text(
            "\n".join(
                [
                    "[device]",
                    'device_id = "local-sim"',
                    'project = "PICU_A100"',
                    "",
                    "[[slots]]",
                    "id = 0",
                    'mode = "rw"',
                    'label = "SysAdmin"',
                    'key = "LOCAL_SIM_SLOT0_KEY"',
                    "",
                ]
            ),
            encoding="utf-8",
        )

    def test_manager_boots_stm_and_sends_heartbeat(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            device_root = Path(tmp)
            manager = create_spi_comm_manager(
                simulation_mode=True,
                timeout_s=0.5,
                heartbeat_interval_s=0.05,
                boot_timeout_s=0.5,
                device_root=device_root,
            )
            try:
                status = manager.start()
                self.assertEqual(status["state"], "app_running")
                self.assertTrue(status["app_running"])
                time.sleep(0.12)
                snapshot = manager.status_snapshot()
                self.assertGreaterEqual(snapshot["heartbeat_count"], 1)
                self.assertEqual(snapshot["last_status"]["state"], "app_running")
                self.assertFalse(snapshot["last_heartbeat_error"])
                self.assertIn("SPI0_CONTROL", snapshot["traffic"]["counters"])
                self.assertGreater(snapshot["traffic"]["counters"]["SPI0_CONTROL"]["tx"], 0)
                self.assertIn("SPI0_CONTROL", snapshot["traffic"]["settings"])
                self.assertEqual(snapshot["traffic"]["settings"]["SPI0_CONTROL"]["speed_hz"], 1000000)
                self.assertIn("SPI0_CONTROL", snapshot["traffic"]["health"])
                self.assertIn("bus_load_percent", snapshot["traffic"]["health"]["SPI0_CONTROL"])
                self.assertIn("data_rate_kbps", snapshot["traffic"]["health"]["SPI0_CONTROL"])
                self.assertIn("pBrakeFront", snapshot["telemetry"]["parameters"])
                self.assertTrue((device_root / "state" / "stm_telemetry.json").exists())
                manager.set_simulated_adc_values({"adc0": 2.0, "adc1": 1.5})
                telemetry = manager.status_snapshot()["telemetry"]
                self.assertEqual(telemetry["parameters"]["pBrakeFront"], 100.0)
                self.assertEqual(telemetry["parameters"]["pBrakeRear"], 30.0)
                self.assertTrue((device_root / "state" / "stm_status.json").exists())
                self.assertTrue((device_root / "state" / "system_logs" / "spi0_control.log").exists())
            finally:
                manager.close()

    def test_loads_stm_io_config_from_project_artefact(self) -> None:
        config = load_stm_io_config(PROJECT_ROOT / "artefacts")
        self.assertTrue(config["enabled"])
        self.assertEqual(config["batch_size"], 128)
        self.assertEqual(config["channels"][0]["parameter"], "pBrakeFront")

    def test_stm_telemetry_file_provides_stm_parameter_values(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            state_file = Path(tmp) / "stm_telemetry.json"
            state_file.write_text(
                json.dumps({"parameters": {"pBrakeFront": 77.5}}),
                encoding="utf-8",
            )
            configure_telemetry_state_file(state_file)
            try:
                value = resolve_param_value(
                    {"name": "pBrakeFront", "producer_source": "stm32_front", "default": 0.0},
                    {"sample_index": 0},
                    {},
                    0,
                )
                self.assertEqual(value, 77.5)
            finally:
                configure_telemetry_state_file(None)

    def test_stm_parameter_does_not_fall_back_to_synthetic(self) -> None:
        configure_telemetry_state_file(None)
        value = resolve_param_value(
            {"name": "pBrakeFront", "producer_source": "stm32_front", "default": 0.0},
            {"sample_index": 0},
            {},
            0,
        )
        self.assertEqual(value, 0.0)

    def test_spi_traffic_requires_session(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            device_root = Path(tmp)
            self._write_hardconfig(device_root)
            manager = create_spi_comm_manager(
                simulation_mode=True,
                timeout_s=0.5,
                heartbeat_interval_s=0.05,
                boot_timeout_s=0.5,
                device_root=device_root,
            )
            try:
                manager.start()
                context = DeviceContext(device_root, spi_comm_manager=manager, session_timeout=30.0)

                basic = context.handle_control("status", {"action": "status"})
                self.assertFalse(basic["authenticated"])
                self.assertNotIn("stm", basic)

                with self.assertRaises(RuntimeError):
                    context.handle_control("spi_traffic_events", {"action": "spi_traffic_events"})

                connected = context.handle_control(
                    "connect",
                    {
                        "action": "connect",
                        "slot": 0,
                        "key": "LOCAL_SIM_SLOT0_KEY",
                        "client_id": "SysAdmin",
                    },
                )
                session = connected["session"]
                payload = {
                    "action": "spi_traffic_events",
                    "session_slot": session["slot"],
                    "session_token": session["session_token"],
                    "bus": "SPI0_CONTROL",
                    "limit": 20,
                }
                events = context.handle_control("spi_traffic_events", payload)
                self.assertTrue(events["events"])

                adc_response = context.handle_control(
                    "stm_sim_set_adc",
                    {
                        "action": "stm_sim_set_adc",
                        "session_slot": session["slot"],
                        "session_token": session["session_token"],
                        "channel": "adc0",
                        "value": 1.8,
                    },
                )
                self.assertEqual(adc_response["adc_values"]["adc0"], 1.8)
                self.assertEqual(adc_response["stm"]["telemetry"]["parameters"]["pBrakeFront"], 90.0)

                status = context.handle_control(
                    "status",
                    {
                        "action": "status",
                        "session_slot": session["slot"],
                        "session_token": session["session_token"],
                    },
                )
                self.assertTrue(status["authenticated"])
                self.assertIn("stm", status)
            finally:
                manager.close()


if __name__ == "__main__":
    unittest.main()
