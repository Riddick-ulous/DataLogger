from __future__ import annotations

import sys
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from spi_comm.can_types import CanFrame
from spi_comm.factory import create_spi_comm_context
from spi_comm.multi_spi_transport import TransportFault
from spi_comm.spi_protocol import SpiBusId
from spi_comm.stm_transport import StmProtocolError, StmTimeoutError


class SimulatedSpiChainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.context = create_spi_comm_context(simulation_mode=True, timeout_s=0.5)

    def tearDown(self) -> None:
        self.context.close()

    def test_get_status_and_start_logging(self) -> None:
        status = self.context.control.get_status()
        self.assertTrue(status["app_running"])
        result = self.context.control.start_logging()
        self.assertTrue(result["logging_active"])

    def test_can_rx_batch_read(self) -> None:
        self.context.simulator.enqueue_can_rx_frame(CanFrame(arbitration_id=0x123, data=b"\x01\x02"))
        result = self.context.data.read_can_rx_batch(batch_size=4)
        self.assertEqual(len(result["frames"]), 1)
        self.assertEqual(result["frames"][0]["arbitration_id"], 0x123)

    def test_can_tx_batch_write(self) -> None:
        frames = [CanFrame(arbitration_id=0x321, data=b"\xAA\xBB")]
        result = self.context.data.write_can_tx_batch(frames)
        self.assertEqual(result["accepted"], 1)
        drained = self.context.simulator.drain_can_tx_frames()
        self.assertEqual(len(drained), 1)
        self.assertEqual(drained[0].arbitration_id, 0x321)

    def test_telemetry_config_and_batch_read(self) -> None:
        self.context.control.set_telemetry_config(
            {
                "entries": [
                    {
                        "channel": "adc0",
                        "parameter": "pBrakeFront",
                        "scale": 50.0,
                        "offset": 0.0,
                        "rate_hz": 100.0,
                    }
                ]
            }
        )
        self.context.simulator.set_adc_values({"adc0": 2.0})
        result = self.context.data.read_telemetry_batch(batch_size=8)
        self.assertTrue(result["samples"])
        self.assertEqual(result["samples"][0]["parameter"], "pBrakeFront")
        self.assertEqual(result["samples"][0]["value"], 100.0)

    def test_enter_and_exit_bootloader(self) -> None:
        enter = self.context.service.enter_bootloader()
        self.assertTrue(enter["boot_mode"])
        exit_info = self.context.service.exit_bootloader()
        self.assertFalse(exit_info["boot_mode"])

    def test_reset_line_resets_state(self) -> None:
        self.context.control.start_logging()
        self.context.reset_stm()
        status = self.context.control.get_status()
        self.assertFalse(status["logging_active"])

    def test_crc_error_detected(self) -> None:
        self.context.transport.inject_fault_once(SpiBusId.SPI0_CONTROL, TransportFault.CRC_ERROR)
        with self.assertRaises(StmProtocolError):
            self.context.control.get_status()

    def test_timeout_error(self) -> None:
        self.context.transport.inject_fault_once(SpiBusId.SPI0_CONTROL, TransportFault.TIMEOUT)
        with self.assertRaises(StmTimeoutError):
            self.context.control.get_status()
