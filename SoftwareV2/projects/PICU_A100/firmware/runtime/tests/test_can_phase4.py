from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = RUNTIME_ROOT.parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from spi_comm.can_types import CanFrame, CanValidationError, ManualClock
from spi_comm.config_artifacts import load_stm_io_config
from spi_comm.factory import create_spi_comm_context
from spi_comm.manager import create_spi_comm_manager
from spi_comm.spi_protocol import CommandId, ResponseStatus, SpiBusId, SpiFrame, decode_frame, encode_frame, encode_payload
from spi_comm.stm_transport import StmProtocolError
from spi_comm.virtual_can_bus import VirtualCanBus, VirtualCanBusConfig
from spi_comm.virtual_can_node import PeriodicFrameDefinition, ResponseDefinition, VirtualCanNode


class CanPhase4Tests(unittest.TestCase):
    def test_stm_io_config_contains_can_config_from_artefact(self) -> None:
        config = load_stm_io_config(PROJECT_ROOT / "artefacts")
        self.assertTrue(config["can"]["enabled"])
        self.assertEqual(config["can"]["mode"], "virtual")
        self.assertEqual(config["can"]["frame_format"], "can_fd")
        self.assertTrue(config["config_id"])

    def test_can_frame_validation_classic_and_fd(self) -> None:
        classic = CanFrame(can_id=0x123, data=b"\x01\x02")
        self.assertFalse(classic.fd_format)
        fd = CanFrame(can_id=0x121, data=bytes(range(16)), fd_format=True, brs=True)
        self.assertEqual(fd.dlc, 10)
        with self.assertRaises(CanValidationError):
            CanFrame(can_id=0x800, data=b"\x00", extended=False)
        with self.assertRaises(CanValidationError):
            CanFrame(can_id=0x100, data=b"\x00" * 9, fd_format=False)
        with self.assertRaises(CanValidationError):
            CanFrame(can_id=0x100, data=b"\x00" * 10, fd_format=True)
        with self.assertRaises(CanValidationError):
            fd.validate(allow_can_fd=False)
        with self.assertRaises(CanValidationError):
            classic.validate(allow_classic_can=False)

    def test_virtual_can_bus_overflow_policies_and_loopback(self) -> None:
        bus = VirtualCanBus(VirtualCanBusConfig(rx_queue_size=1, tx_queue_size=1, overflow_policy_rx="drop_oldest"))
        bus.inject_from_bus(CanFrame(can_id=0x100, data=b"\x01"))
        bus.inject_from_bus(CanFrame(can_id=0x101, data=b"\x02"))
        frames = bus.read_for_stm(4)
        self.assertEqual([frame.can_id for frame in frames], [0x101])
        self.assertEqual(bus.status()["rx_overflows"], 1)

        bus = VirtualCanBus(VirtualCanBusConfig(rx_queue_size=1, overflow_policy_rx="drop_newest"))
        bus.inject_from_bus(CanFrame(can_id=0x100, data=b"\x01"))
        bus.inject_from_bus(CanFrame(can_id=0x101, data=b"\x02"))
        frames = bus.read_for_stm(4)
        self.assertEqual([frame.can_id for frame in frames], [0x100])
        self.assertEqual(bus.status()["rx_overflows"], 1)

        no_loop = VirtualCanBus(VirtualCanBusConfig(loopback_enabled=False))
        no_loop.send_from_stm(CanFrame(can_id=0x200, data=b"\x01"))
        self.assertFalse(no_loop.read_for_stm(4))
        loop = VirtualCanBus(VirtualCanBusConfig(loopback_enabled=True))
        loop.send_from_stm(CanFrame(can_id=0x200, data=b"\x01"))
        self.assertEqual(loop.read_for_stm(4)[0].can_id, 0x200)

    def test_simnode_periodic_and_response(self) -> None:
        clock = ManualClock()
        bus = VirtualCanBus()
        node = VirtualCanNode(
            periodic_frames=[PeriodicFrameDefinition(can_id=0x120, payload="counter_u32", period_ms=100)],
            responses=[ResponseDefinition(request_id=0x700, response_id=0x708, payload="echo")],
        )
        bus.attach_node(node)
        bus.tick(clock.now())
        self.assertEqual(bus.read_for_stm(4, tick=False)[0].can_id, 0x120)
        clock.advance(0.1)
        bus.tick(clock.now())
        self.assertEqual(bus.read_for_stm(4, tick=False)[0].can_id, 0x120)
        bus.send_from_stm(CanFrame(can_id=0x700, data=b"\xAA"))
        response = bus.read_for_stm(4, tick=False)[0]
        self.assertEqual(response.can_id, 0x708)
        self.assertEqual(response.data, b"\xAA")

    def test_stm_can_rx_tx_fd_and_wrong_bus(self) -> None:
        context = create_spi_comm_context(simulation_mode=True, timeout_s=0.5, can_config={"allow_can_fd": True})
        try:
            context.simulator.inject_can_rx_frame(CanFrame(can_id=0x121, data=bytes(range(16)), fd_format=True, brs=True))
            batch = context.data.read_can_rx_batch(batch_size=4)
            self.assertEqual(batch["frames"][0]["can_id"], 0x121)
            self.assertTrue(batch["frames"][0]["fd_format"])

            tx = CanFrame(can_id=0x321, data=bytes(range(16)), fd_format=True, brs=True)
            result = context.data.write_can_tx_batch([tx])
            self.assertEqual(result["accepted"], 1)
            self.assertEqual(context.simulator.drain_can_tx_frames()[-1].can_id, 0x321)

            wrong = SpiFrame(
                bus_id=SpiBusId.SPI0_CONTROL,
                command_id=CommandId.READ_CAN_RX_BATCH,
                sequence_number=99,
                payload=encode_payload({"batch_size": 1}),
            )
            response = context.transport.transfer(SpiBusId.SPI0_CONTROL, encode_frame(wrong))
            decoded = decode_frame(response)
            self.assertEqual(decoded.response_status, ResponseStatus.WRONG_BUS)
        finally:
            context.close()

    def test_can_disabled_returns_error(self) -> None:
        context = create_spi_comm_context(simulation_mode=True, timeout_s=0.5, can_config={"enabled": False})
        try:
            with self.assertRaisesRegex(StmProtocolError, "CAN disabled"):
                context.data.write_can_tx_batch([CanFrame(can_id=0x100, data=b"\x01")])
            status = context.control.get_can_status()
            self.assertFalse(status["enabled"])
        finally:
            context.close()

    def test_manager_status_contains_can_status_and_config_id(self) -> None:
        config = load_stm_io_config(PROJECT_ROOT / "artefacts")
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            manager = create_spi_comm_manager(
                simulation_mode=True,
                timeout_s=0.5,
                heartbeat_interval_s=0.05,
                boot_timeout_s=0.5,
                device_root=Path(tmp),
                can_config=config["can"],
                telemetry_enabled=False,
            )
            try:
                manager.start()
                snapshot = manager.status_snapshot()
                self.assertTrue(snapshot["can"]["enabled"])
                self.assertEqual(snapshot["can"]["config_id"], config["config_id"])
                manager.inject_can_rx_frame(CanFrame(can_id=0x123, data=b"\x01"))
                self.assertTrue(manager.can_events(limit=10))
            finally:
                manager.close()


if __name__ == "__main__":
    unittest.main()
