from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = RUNTIME_ROOT.parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from can_processing import build_routing_config, load_can_artifact_bundle
from spi_comm.can_types import CanFrame
from spi_comm.factory import create_spi_comm_context
from spi_comm.manager import create_spi_comm_manager
from spi_comm.spi_protocol import CommandId, ResponseStatus, SpiBusId, SpiFrame, decode_frame, encode_frame, encode_payload
from spi_comm.stm_transport import StmProtocolError


class CanPhase5RoutingTests(unittest.TestCase):
    def test_can_routing_artifact_compiles(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        routing = build_routing_config(bundle["routing_config"])
        self.assertTrue(routing.config_hash)
        self.assertEqual(len(routing.rx_routes), 1)
        self.assertEqual(len(routing.tx_allow), 1)

    def test_apply_routing_config_and_status_via_spi0(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        routing = build_routing_config(bundle["routing_config"])
        context = create_spi_comm_context(simulation_mode=True, timeout_s=0.5, can_config={"enabled": True, "channel": "can0"})
        try:
            result = context.control.apply_can_routing_config(routing.to_transport_dict())
            self.assertTrue(result["applied"])
            self.assertEqual(result["config_hash"], routing.config_hash)
            status = context.control.get_can_routing_status()
            self.assertEqual(status["active_routing_config_hash"], routing.config_hash)
            self.assertTrue(status["routing_active"])
        finally:
            context.close()

    def test_wrong_bus_for_routing_command_returns_wrong_bus(self) -> None:
        context = create_spi_comm_context(simulation_mode=True, timeout_s=0.5, can_config={"enabled": True, "channel": "can0"})
        try:
            wrong = SpiFrame(
                bus_id=SpiBusId.SPI1_DATA,
                command_id=CommandId.APPLY_CAN_ROUTING_CONFIG,
                sequence_number=3,
                payload=encode_payload({"schema_version": 1, "config_hash": "abc", "rx_routes": [], "tx_allow": []}),
            )
            response = context.transport.transfer(SpiBusId.SPI1_DATA, encode_frame(wrong))
            decoded = decode_frame(response)
            self.assertEqual(decoded.response_status, ResponseStatus.WRONG_BUS)
        finally:
            context.close()

    def test_routing_filters_rx_and_tx(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        routing = build_routing_config(bundle["routing_config"])
        context = create_spi_comm_context(simulation_mode=True, timeout_s=0.5, can_config={"enabled": True, "channel": "can0"})
        try:
            context.control.apply_can_routing_config(routing.to_transport_dict())
            context.simulator.inject_can_rx_frame(CanFrame(can_id=0x120, data=b"\x01"))
            context.simulator.inject_can_rx_frame(CanFrame(can_id=0x121, data=b"\x02"))
            batch = context.data.read_can_rx_batch(batch_size=8)
            self.assertEqual([frame["can_id"] for frame in batch["frames"]], [0x120])

            ok = context.data.write_can_tx_batch([CanFrame(can_id=0x700, data=b"\xAA")])
            self.assertEqual(ok["accepted"], 1)
            with self.assertRaisesRegex(StmProtocolError, "routing"):
                context.data.write_can_tx_batch([CanFrame(can_id=0x701, data=b"\xBB")])
        finally:
            context.close()

    def test_manager_applies_routing_on_start_and_exposes_hash(self) -> None:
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
                snapshot = manager.status_snapshot()
                self.assertEqual(
                    snapshot["can"]["active_routing_config_hash"],
                    bundle["routing_config"]["schema"]["config_hash"],
                )
            finally:
                manager.close()


if __name__ == "__main__":
    unittest.main()
