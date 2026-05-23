from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import List, Optional

from spi_comm.bootloader_sim import BootloaderSimulator
from spi_comm.can_types import AdcSample, CanFrame, ErrorStatus, GpioState, QueueStatus
from spi_comm.gpio_sim import GpioSimulator
from spi_comm.spi_protocol import (
    CommandId,
    ResponseStatus,
    SpiBusId,
    SpiFrame,
    build_response,
    decode_frame,
    decode_payload,
    encode_frame,
    encode_payload,
    expected_bus_for_command,
    validate_bus_for_command,
)
from spi_comm.stm_transport import StmTimeoutError

LOGGER = logging.getLogger(__name__)


@dataclass
class _SimulatorEnvelope:
    bus_id: SpiBusId
    tx: bytes
    response_queue: "queue.Queue[object]"


class STM32MultiSpiSimulator:
    """Threaded STM32 simulator with three logical SPI buses and GPIO/reset state."""

    def __init__(self):
        self.rx_queue = queue.Queue()
        self.tx_queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="stm32_multi_spi_simulator", daemon=True)
        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()
        self.protocol_version = 1
        self.bootloader = BootloaderSimulator()
        self.gpio = GpioSimulator()
        self.app_running = True
        self.logging_active = False
        self.can_rx_queue = []
        self.can_tx_queue = []
        self.queue_status = QueueStatus()
        self.error_status = ErrorStatus()
        self.adc_values = {"adc0": 1.23, "adc1": 2.34, "adc2": 3.45}
        self.can_filters = []
        self.last_heartbeat_ms = 0

    @property
    def is_running(self) -> bool:
        return self._thread.is_alive()

    def start(self) -> None:
        if self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="stm32_multi_spi_simulator", daemon=True)
        self._stop_event.clear()
        self._thread.start()
        LOGGER.info("STM32 multi-SPI simulator started")

    def stop(self) -> None:
        if not self._thread.is_alive():
            return
        self._stop_event.set()
        self.rx_queue.put(None)
        self._thread.join(timeout=2.0)
        LOGGER.info("STM32 multi-SPI simulator stopped")

    def reset(self) -> None:
        with self._state_lock:
            boot_requested = self.gpio.state.boot_or_service_req
            self.bootloader = BootloaderSimulator(boot_mode=boot_requested)
            self.gpio.reset()
            self.logging_active = False
            self.app_running = not boot_requested
            self.can_rx_queue = []
            self.can_tx_queue = []
            self.queue_status = QueueStatus()
            self.error_status = ErrorStatus()
            self.last_heartbeat_ms = 0
            self._update_irq_locked()

    def assert_reset(self) -> None:
        self.gpio.assert_reset()
        self.reset()
        self.gpio.clear_reset()

    def submit(self, bus_id: SpiBusId, tx: bytes, timeout: float = 1.0) -> bytes:
        if not self._thread.is_alive():
            raise StmTimeoutError("STM32 multi-SPI simulator is not running")
        response_queue = queue.Queue(maxsize=1)
        self.rx_queue.put(_SimulatorEnvelope(bus_id=bus_id, tx=tx, response_queue=response_queue))
        try:
            result = response_queue.get(timeout=timeout)
        except queue.Empty as exc:
            raise StmTimeoutError("STM32 multi-SPI simulator did not answer in time") from exc
        if isinstance(result, Exception):
            raise result
        return result

    def enqueue_can_rx_frame(self, frame: CanFrame) -> None:
        with self._state_lock:
            self.can_rx_queue.append(frame)
            self.queue_status.can_rx_pending = len(self.can_rx_queue)
            self._update_irq_locked()

    def drain_can_tx_frames(self) -> List[CanFrame]:
        with self._state_lock:
            frames = list(self.can_tx_queue)
            self.can_tx_queue = []
            self.queue_status.can_tx_pending = 0
            return frames

    def _run(self) -> None:
        while not self._stop_event.is_set():
            envelope = self.rx_queue.get()
            if envelope is None:
                continue
            try:
                response = self._handle_transfer(envelope.bus_id, envelope.tx)
            except Exception as exc:
                LOGGER.exception("STM32 multi-SPI simulator request failed")
                response = self._error_response(envelope.bus_id, envelope.tx, ResponseStatus.ERROR, str(exc))
            envelope.response_queue.put(response)
            self.tx_queue.put(response)

    def _handle_transfer(self, bus_id: SpiBusId, tx: bytes) -> bytes:
        request = decode_frame(tx)
        payload = decode_payload(request.payload)
        if bus_id != request.bus_id:
            return build_response(request=request, status=ResponseStatus.WRONG_BUS, payload={"reason": "transport bus mismatch"})
        if not validate_bus_for_command(request.bus_id, request.command_id):
            return build_response(
                request=request,
                status=ResponseStatus.WRONG_BUS,
                payload={"expected_bus": int(expected_bus_for_command(request.command_id))},
            )
        if request.bus_id == SpiBusId.SPI0_CONTROL:
            return self._handle_control(request, payload)
        if request.bus_id == SpiBusId.SPI1_DATA:
            return self._handle_data(request, payload)
        if request.bus_id == SpiBusId.SPI2_SERVICE:
            return self._handle_service(request, payload)
        return build_response(request=request, status=ResponseStatus.ERROR, payload={"reason": "unsupported bus"})

    def _handle_control(self, request: SpiFrame, payload: dict) -> bytes:
        if request.command_id == CommandId.GET_STATUS:
            with self._state_lock:
                body = {
                    "boot_mode": self.bootloader.boot_mode,
                    "app_running": self.app_running,
                    "logging_active": self.logging_active,
                    "protocol_version": self.protocol_version,
                    "queue_status": self.queue_status.to_dict(),
                }
            return build_response(request=request, status=ResponseStatus.OK, payload=body)
        if request.command_id == CommandId.GET_PROTOCOL_VERSION:
            return build_response(request=request, status=ResponseStatus.OK, payload={"protocol_version": self.protocol_version})
        if request.command_id == CommandId.HEARTBEAT:
            with self._state_lock:
                self.last_heartbeat_ms = int(time.time() * 1000)
            return build_response(request=request, status=ResponseStatus.OK, payload={"tick_ms": self.last_heartbeat_ms})
        if request.command_id == CommandId.START_LOGGING:
            with self._state_lock:
                self.logging_active = True
            return build_response(request=request, status=ResponseStatus.OK, payload={"logging_active": True})
        if request.command_id == CommandId.STOP_LOGGING:
            with self._state_lock:
                self.logging_active = False
            return build_response(request=request, status=ResponseStatus.OK, payload={"logging_active": False})
        if request.command_id == CommandId.SET_CAN_FILTER:
            entry = {"filter_id": int(payload.get("filter_id", 0)), "mask": int(payload.get("mask", 0))}
            with self._state_lock:
                self.can_filters.append(entry)
            return build_response(request=request, status=ResponseStatus.OK, payload=entry)
        if request.command_id == CommandId.READ_GPIO:
            return build_response(request=request, status=ResponseStatus.OK, payload=self.gpio.state.to_dict())
        if request.command_id == CommandId.WRITE_GPIO:
            self.gpio.write_from_raspberry(
                ready=payload.get("rpi_ready_to_stm"),
                service_req=payload.get("boot_or_service_req"),
            )
            return build_response(request=request, status=ResponseStatus.OK, payload=self.gpio.state.to_dict())
        if request.command_id == CommandId.READ_ADC:
            channels = payload.get("channels") or list(self.adc_values.keys())
            samples = [AdcSample(channel=str(name), value=float(self.adc_values.get(str(name), 0.0))).to_dict() for name in channels]
            return build_response(request=request, status=ResponseStatus.OK, payload={"samples": samples})
        if request.command_id == CommandId.GET_ERROR_STATUS:
            return build_response(request=request, status=ResponseStatus.OK, payload={"error_flags": self.error_status.to_dict()})
        return build_response(request=request, status=ResponseStatus.UNKNOWN_COMMAND, payload={})

    def _handle_data(self, request: SpiFrame, payload: dict) -> bytes:
        if request.command_id == CommandId.READ_CAN_RX_BATCH:
            batch_size = int(payload.get("batch_size", 16))
            with self._state_lock:
                frames = self.can_rx_queue[:batch_size]
                self.can_rx_queue = self.can_rx_queue[batch_size:]
                self.queue_status.can_rx_pending = len(self.can_rx_queue)
                self._update_irq_locked()
            return build_response(
                request=request,
                status=ResponseStatus.OK,
                payload={"frames": [frame.to_dict() for frame in frames], "queue_status": self.queue_status.to_dict()},
            )
        if request.command_id == CommandId.WRITE_CAN_TX_BATCH:
            frames = [CanFrame.from_dict(item) for item in payload.get("frames", [])]
            with self._state_lock:
                self.can_tx_queue.extend(frames)
                self.queue_status.can_tx_pending = len(self.can_tx_queue)
            return build_response(request=request, status=ResponseStatus.OK, payload={"accepted": len(frames)})
        if request.command_id == CommandId.GET_DATA_QUEUE_STATUS:
            return build_response(request=request, status=ResponseStatus.OK, payload=self.queue_status.to_dict())
        if request.command_id == CommandId.CLEAR_CAN_QUEUES:
            with self._state_lock:
                self.can_rx_queue = []
                self.can_tx_queue = []
                self.queue_status.can_rx_pending = 0
                self.queue_status.can_tx_pending = 0
                self._update_irq_locked()
            return build_response(request=request, status=ResponseStatus.OK, payload=self.queue_status.to_dict())
        return build_response(request=request, status=ResponseStatus.UNKNOWN_COMMAND, payload={})

    def _handle_service(self, request: SpiFrame, payload: dict) -> bytes:
        if request.command_id == CommandId.ENTER_BOOTLOADER:
            with self._state_lock:
                self.bootloader.enter()
                self.app_running = False
                self.logging_active = False
            return build_response(request=request, status=ResponseStatus.OK, payload=self.bootloader.get_info())
        if request.command_id == CommandId.EXIT_BOOTLOADER:
            with self._state_lock:
                self.bootloader.exit()
                self.app_running = True
            return build_response(request=request, status=ResponseStatus.OK, payload=self.bootloader.get_info())
        if request.command_id == CommandId.BOOT_GET_INFO:
            return build_response(request=request, status=ResponseStatus.OK, payload=self.bootloader.get_info())
        if request.command_id == CommandId.BOOT_FLASH_BEGIN:
            return build_response(request=request, status=ResponseStatus.OK, payload=self.bootloader.flash_begin())
        if request.command_id == CommandId.BOOT_FLASH_WRITE_CHUNK:
            return build_response(request=request, status=ResponseStatus.OK, payload=self.bootloader.flash_write_chunk())
        if request.command_id == CommandId.BOOT_FLASH_VERIFY:
            return build_response(request=request, status=ResponseStatus.OK, payload=self.bootloader.flash_verify())
        if request.command_id == CommandId.BOOT_REBOOT_TO_APP:
            with self._state_lock:
                result = self.bootloader.reboot_to_app()
                self.app_running = True
            return build_response(request=request, status=ResponseStatus.OK, payload=result)
        return build_response(request=request, status=ResponseStatus.UNKNOWN_COMMAND, payload={})

    def _error_response(self, bus_id: SpiBusId, tx: bytes, status: ResponseStatus, reason: str) -> bytes:
        try:
            request = decode_frame(tx)
        except Exception:
            return encode_frame(
                SpiFrame(
                    bus_id=bus_id,
                    command_id=CommandId.GET_STATUS,
                    sequence_number=0,
                    payload=encode_payload({"reason": reason}),
                    response_status=status,
                )
            )
        return build_response(request=request, status=status, payload={"reason": reason})

    def _update_irq_locked(self) -> None:
        self.gpio.set_irq(bool(self.can_rx_queue or any(self.error_status.flags.values())))
