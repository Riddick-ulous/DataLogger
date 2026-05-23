from __future__ import annotations

import sys
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from spi_comm.spi_protocol import (
    CommandId,
    ResponseStatus,
    SpiBusId,
    SpiFrame,
    decode_frame,
    decode_payload,
    encode_frame,
    encode_payload,
)
from spi_comm.stm_multi_spi_simulator import STM32MultiSpiSimulator


class Stm32SimulatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.simulator = STM32MultiSpiSimulator()
        self.simulator.start()

    def tearDown(self) -> None:
        self.simulator.stop()

    def test_wrong_bus_returns_wrong_bus(self) -> None:
        request = SpiFrame(
            bus_id=SpiBusId.SPI1_DATA,
            command_id=CommandId.GET_STATUS,
            sequence_number=1,
            payload=encode_payload({}),
        )
        response = self.simulator.submit(SpiBusId.SPI1_DATA, encode_frame(request), timeout=0.5)
        decoded = decode_frame(response)
        self.assertEqual(decoded.response_status, ResponseStatus.WRONG_BUS)

    def test_reset_with_service_request_enters_boot(self) -> None:
        self.simulator.gpio.write_from_raspberry(service_req=True)
        self.simulator.assert_reset()
        request = SpiFrame(
            bus_id=SpiBusId.SPI0_CONTROL,
            command_id=CommandId.GET_STATUS,
            sequence_number=1,
            payload=encode_payload({}),
        )
        response = self.simulator.submit(SpiBusId.SPI0_CONTROL, encode_frame(request), timeout=0.5)
        body = decode_payload(decode_frame(response).payload)
        self.assertTrue(body["boot_mode"])
        self.assertFalse(body["app_running"])
