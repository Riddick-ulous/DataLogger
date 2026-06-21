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
    def test_routing_parser_normalizes_supported_can_id_forms(self) -> None:
        for raw in (1792, 0x700, "0x700", "1792"):
            with self.subTest(raw=raw):
                routing = build_routing_config(
                    {
                        "schema": {"version": 1, "config_hash": "test"},
                        "rx_routes": [{"network": "can0", "can_id": raw, "extended": False, "fd_format": False, "enabled": True}],
                        "tx_allow": [{"network": "can0", "can_id": raw, "extended": False, "fd_format": False, "enabled": True}],
                    }
                )
                self.assertEqual(routing.rx_routes[0].can_id, 0x700)
                self.assertEqual(routing.tx_allow[0].can_id, 0x700)

    def test_routing_parser_rejects_invalid_and_out_of_range_can_ids(self) -> None:
        for raw in ("not-a-can-id", -1, "0x800"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    build_routing_config(
                        {
                            "schema": {"version": 1, "config_hash": "bad"},
                            "tx_allow": [{"network": "can0", "can_id": raw, "extended": False, "fd_format": False}],
                        }
                    )

        extended = build_routing_config(
            {
                "schema": {"version": 1, "config_hash": "ext"},
                "tx_allow": [{"network": "can0", "can_id": "0x800", "extended": True, "fd_format": False}],
            }
        )
        self.assertEqual(extended.tx_allow[0].can_id, 0x800)

    def test_can_routing_artifact_compiles(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        routing = build_routing_config(bundle["routing_config"])
        self.assertTrue(routing.config_hash)
        self.assertGreaterEqual(len(routing.rx_routes), 1)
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
            self.assertEqual(status["tx_allow_active"], 1)
            self.assertTrue(any(item.get("can_id") == "0x700" for item in status.get("tx_allow_debug", [])))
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
        allowed_rx = next(route for route in routing.rx_routes if route.enabled)
        blocked_rx_id = 0x7FE if allowed_rx.can_id != 0x7FE else 0x7FD
        context = create_spi_comm_context(simulation_mode=True, timeout_s=0.5, can_config={"enabled": True, "channel": "can0"})
        try:
            context.control.apply_can_routing_config(routing.to_transport_dict())
            context.simulator.inject_can_rx_frame(CanFrame(can_id=allowed_rx.can_id, data=b"\x01"))
            context.simulator.inject_can_rx_frame(CanFrame(can_id=blocked_rx_id, data=b"\x02"))
            batch = context.data.read_can_rx_batch(batch_size=8)
            self.assertEqual([frame["can_id"] for frame in batch["frames"]], [allowed_rx.can_id])

            ok = context.data.write_can_tx_batch([CanFrame(can_id=0x700, data=b"\xAA")])
            self.assertEqual(ok["accepted"], 1)
            with self.assertRaisesRegex(StmProtocolError, "routing"):
                context.data.write_can_tx_batch([CanFrame(can_id=0x701, data=b"\xBB")])
        finally:
            context.close()

    def test_routing_uses_logical_can0_network_when_sim_channel_is_vcan0(self) -> None:
        routing = build_routing_config(
            {
                "schema": {"version": 1, "config_hash": "logical"},
                "tx_allow": [{"network": "can0", "can_id": "0x700", "extended": False, "fd_format": False, "enabled": True}],
            }
        )
        context = create_spi_comm_context(simulation_mode=True, timeout_s=0.5, can_config={"enabled": True, "channel": "vcan0"})
        try:
            context.control.apply_can_routing_config(routing.to_transport_dict())
            status = context.control.get_can_routing_status()
            self.assertEqual(status["routing_network"], "can0")
            self.assertEqual(status["tx_allow_active"], 1)
            ok = context.data.write_can_tx_batch([CanFrame(can_id=0x700, data=b"\x02" + b"\x00" * 7)])
            self.assertEqual(ok["accepted"], 1)
        finally:
            context.close()

    def test_routing_blocks_id_extended_and_fd_mismatches(self) -> None:
        routing = build_routing_config(
            {
                "schema": {"version": 1, "config_hash": "mismatch"},
                "tx_allow": [{"network": "can0", "can_id": "0x700", "extended": False, "fd_format": False, "enabled": True}],
            }
        )
        context = create_spi_comm_context(simulation_mode=True, timeout_s=0.5, can_config={"enabled": True, "channel": "can0"})
        try:
            context.control.apply_can_routing_config(routing.to_transport_dict())
            with self.assertRaisesRegex(StmProtocolError, "routing"):
                context.data.write_can_tx_batch([CanFrame(can_id=0x701, data=b"\x01")])
            with self.assertRaisesRegex(StmProtocolError, "routing"):
                context.data.write_can_tx_batch([CanFrame(can_id=0x700, data=b"\x01", extended=True)])
            with self.assertRaisesRegex(StmProtocolError, "routing"):
                context.data.write_can_tx_batch([CanFrame(can_id=0x700, data=b"\x01", fd_format=True)])
        finally:
            context.close()

    def test_disabled_tx_allow_entry_is_ignored(self) -> None:
        routing = build_routing_config(
            {
                "schema": {"version": 1, "config_hash": "disabled"},
                "tx_allow": [{"network": "can0", "can_id": "0x700", "extended": False, "fd_format": False, "enabled": False}],
            }
        )
        context = create_spi_comm_context(simulation_mode=True, timeout_s=0.5, can_config={"enabled": True, "channel": "can0"})
        try:
            context.control.apply_can_routing_config(routing.to_transport_dict())
            status = context.control.get_can_routing_status()
            self.assertEqual(status["tx_allow_active"], 0)
            ok = context.data.write_can_tx_batch([CanFrame(can_id=0x701, data=b"\x01")])
            self.assertEqual(ok["accepted"], 1)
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

    def test_manager_can_apply_routing_reloads_active_artifact_without_restart(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            device_root = Path(tmp)
            active = device_root / "artefacts" / "active"
            active.mkdir(parents=True)
            (active / "can_routing_config.toml").write_text(
                """
[schema]
version = 1
config_hash = "manual"

[[tx_allow]]
network = "can0"
can_id = "0x700"
extended = false
fd_format = false
enabled = true
""".strip(),
                encoding="utf-8",
            )
            manager = create_spi_comm_manager(
                simulation_mode=True,
                timeout_s=0.5,
                heartbeat_interval_s=0.05,
                boot_timeout_s=0.5,
                device_root=device_root,
                telemetry_enabled=False,
                can_config={"enabled": True, "channel": "vcan0"},
                can_artifacts={},
            )
            try:
                manager.start()
                result = manager.apply_can_routing()
                self.assertTrue(result["applied"])
                self.assertEqual(result["status"]["tx_allow_active"], 1)
                ok = manager.send_can_tx_frame(CanFrame(can_id=0x700, data=b"\x02" + b"\x00" * 7))
                self.assertEqual(ok["accepted"], 1)
            finally:
                manager.close()


if __name__ == "__main__":
    unittest.main()
