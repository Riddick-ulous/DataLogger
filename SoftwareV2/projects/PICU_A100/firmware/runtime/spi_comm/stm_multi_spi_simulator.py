from __future__ import annotations

import logging
import math
import queue
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import List, Mapping, Optional

from can_processing.routing import build_routing_config_from_transport
from spi_comm.bootloader_sim import BootloaderSimulator
from spi_comm.can_monitoring import CanTrafficRecorder
from spi_comm.can_types import AdcSample, CanFrame, CanValidationError, ErrorStatus, GpioState, QueueStatus, decode_can_batch, encode_can_batch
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
from spi_comm.virtual_can_bus import VirtualCanBus, VirtualCanBusConfig
from spi_comm.virtual_can_node import VirtualCanNode

LOGGER = logging.getLogger(__name__)


class StmLifecycleState(str, Enum):
    RESET = "reset"
    BOOT_ROM = "boot_rom"
    APP_INIT = "app_init"
    APP_RUNNING = "app_running"
    BOOTLOADER = "bootloader"
    FAULT = "fault"


@dataclass
class _SimulatorEnvelope:
    bus_id: SpiBusId
    tx: bytes
    response_queue: "queue.Queue[object]"


class STM32MultiSpiSimulator:
    """Threaded STM32 simulator with three logical SPI buses and GPIO/reset state."""

    def __init__(self, *, can_config: Optional[Mapping[str, object]] = None, can_traffic_recorder: Optional[CanTrafficRecorder] = None):
        self.rx_queue = queue.Queue()
        self.tx_queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="stm32_multi_spi_simulator", daemon=True)
        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()
        self.protocol_version = 1
        self.bootloader = BootloaderSimulator()
        self.gpio = GpioSimulator()
        self.lifecycle_state = StmLifecycleState.APP_RUNNING
        self.app_running = True
        self.logging_active = False
        self.queue_status = QueueStatus()
        self.error_status = ErrorStatus()
        self.adc_values = {"adc0": 1.23, "adc1": 2.34, "adc2": 3.45}
        self.adc_sim_started_s = time.monotonic()
        self.adc_sim_profiles = {
            "adc0": {"base": 1.23, "amplitude": 0.22, "period_s": 6.0, "phase": 0.0},
            "adc1": {"base": 2.34, "amplitude": 0.55, "period_s": 8.0, "phase": 1.2},
        }
        self.adc_manual_overrides: set[str] = set()
        self.telemetry_config = [
            {"channel": "adc0", "parameter": "pBrakeFront", "scale": 50.0, "offset": 0.0, "rate_hz": 50.0},
            {"channel": "adc1", "parameter": "pBrakeRear", "scale": 20.0, "offset": 0.0, "rate_hz": 50.0},
        ]
        self.telemetry_queue = []
        self.telemetry_sequence = 0
        self.telemetry_last_sample_s = time.monotonic()
        self.telemetry_max_queue_depth = 2048
        self.can_filters = []
        self.can_config = dict(can_config or {})
        self.can_bus = self._create_can_bus(self.can_config, can_traffic_recorder)
        self.active_routing_config_hash = ""
        self.last_heartbeat_ms = 0
        self.boot_count = 1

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
            self.can_bus.clear()
            self.telemetry_queue = []
            self.telemetry_sequence = 0
            self.telemetry_last_sample_s = time.monotonic()
            self.adc_sim_started_s = self.telemetry_last_sample_s
            self.adc_manual_overrides = set()
            self.queue_status = QueueStatus()
            self.error_status = ErrorStatus()
            self.last_heartbeat_ms = 0
            self.active_routing_config_hash = ""
            if boot_requested:
                self.lifecycle_state = StmLifecycleState.BOOTLOADER
                self.app_running = False
            else:
                self._boot_application_locked()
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
            self.can_bus.inject_from_bus(frame)
            status = self.can_bus.status()
            self.queue_status.can_rx_pending = int(status.get("rx_queue_depth", 0))
            self._update_irq_locked()

    def drain_can_tx_frames(self) -> List[CanFrame]:
        with self._state_lock:
            frames = self.can_bus.observe_tx()
            return frames

    def get_can_status(self) -> dict:
        with self._state_lock:
            return self._can_status_locked()

    def inject_can_rx_frame(self, frame: CanFrame) -> dict:
        with self._state_lock:
            self.can_bus.inject_from_bus(frame)
            self._update_irq_locked()
            return self._can_status_locked()

    def set_adc_values(self, values: Mapping[str, float]) -> dict:
        with self._state_lock:
            for channel, value in values.items():
                channel_id = str(channel)
                parsed_value = float(value)
                self.adc_values[channel_id] = parsed_value
                self.adc_manual_overrides.add(channel_id)
                if channel_id in self.adc_sim_profiles:
                    self.adc_sim_profiles[channel_id]["base"] = parsed_value
            min_interval = min((1.0 / max(float(entry.get("rate_hz", 1.0)), 0.1)) for entry in self.telemetry_config)
            self.telemetry_queue = []
            self.telemetry_last_sample_s = time.monotonic() - (min_interval * 2.0)
            return dict(self.adc_values)

    def get_adc_values(self) -> dict:
        with self._state_lock:
            return dict(self.adc_values)

    def set_telemetry_config(self, config: Mapping[str, object]) -> dict:
        entries = config.get("entries", []) if isinstance(config, Mapping) else []
        if not isinstance(entries, list):
            raise ValueError("telemetry config entries must be a list")
        normalized = []
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            channel = str(entry.get("channel", "")).strip()
            parameter = str(entry.get("parameter", "")).strip()
            if not channel or not parameter:
                continue
            normalized.append(
                {
                    "channel": channel,
                    "parameter": parameter,
                    "scale": float(entry.get("scale", 1.0)),
                    "offset": float(entry.get("offset", 0.0)),
                    "rate_hz": max(float(entry.get("rate_hz", 50.0)), 0.1),
                }
            )
        if not normalized:
            raise ValueError("telemetry config has no valid entries")
        with self._state_lock:
            self.telemetry_config = normalized
            self.telemetry_queue = []
            self.telemetry_sequence = 0
            self.telemetry_last_sample_s = time.monotonic()
            return {"entries": list(self.telemetry_config)}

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
                    "state": self.lifecycle_state.value,
                    "boot_mode": self.bootloader.boot_mode,
                    "app_running": self.app_running,
                    "logging_active": self.logging_active,
                    "protocol_version": self.protocol_version,
                    "boot_count": self.boot_count,
                    "last_heartbeat_ms": self.last_heartbeat_ms,
                    "queue_status": self.queue_status.to_dict(),
                    "telemetry_pending": len(self.telemetry_queue),
                    "telemetry_config_count": len(self.telemetry_config),
                    "can": self.can_bus.status(),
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
            with self._state_lock:
                channels = payload.get("channels") or list(self.adc_values.keys())
                samples = [
                    AdcSample(channel=str(name), value=float(self.adc_values.get(str(name), 0.0))).to_dict()
                    for name in channels
                ]
            return build_response(request=request, status=ResponseStatus.OK, payload={"samples": samples})
        if request.command_id == CommandId.GET_ERROR_STATUS:
            return build_response(request=request, status=ResponseStatus.OK, payload={"error_flags": self.error_status.to_dict()})
        if request.command_id == CommandId.SET_TELEMETRY_CONFIG:
            try:
                result = self.set_telemetry_config(payload)
            except Exception as exc:
                return build_response(request=request, status=ResponseStatus.ERROR, payload={"reason": str(exc)})
            return build_response(request=request, status=ResponseStatus.OK, payload=result)
        if request.command_id == CommandId.GET_CAN_STATUS:
            with self._state_lock:
                return build_response(request=request, status=ResponseStatus.OK, payload=self._can_status_locked())
        if request.command_id == CommandId.APPLY_CAN_ROUTING_CONFIG:
            try:
                result = self._apply_can_routing_config(payload)
            except Exception as exc:
                return build_response(request=request, status=ResponseStatus.ERROR, payload={"reason": str(exc)})
            return build_response(request=request, status=ResponseStatus.OK, payload=result)
        if request.command_id == CommandId.GET_CAN_ROUTING_STATUS:
            with self._state_lock:
                return build_response(request=request, status=ResponseStatus.OK, payload=self.can_bus.routing_status())
        return build_response(request=request, status=ResponseStatus.UNKNOWN_COMMAND, payload={})

    def _handle_data(self, request: SpiFrame, payload: dict) -> bytes:
        if request.command_id == CommandId.READ_CAN_RX_BATCH:
            batch_size = int(payload.get("batch_size", 16))
            with self._state_lock:
                frames = self.can_bus.read_for_stm(batch_size)
                status = self._can_status_locked()
                self.queue_status.can_rx_pending = int(status.get("rx_queue_depth", 0))
                self._update_irq_locked()
            return build_response(
                request=request,
                status=ResponseStatus.OK,
                payload={
                    "batch_hex": encode_can_batch(frames).hex(),
                    "frames": [frame.to_dict() for frame in frames],
                    "queue_status": self.queue_status.to_dict(),
                    "can": status,
                },
            )
        if request.command_id == CommandId.WRITE_CAN_TX_BATCH:
            try:
                if payload.get("batch_hex"):
                    frames = decode_can_batch(bytes.fromhex(str(payload.get("batch_hex"))))
                else:
                    frames = [CanFrame.from_dict(item) for item in payload.get("frames", [])]
                for frame in frames:
                    frame.validate(
                        allow_classic_can=bool(self.can_bus.config.allow_classic_can),
                        allow_can_fd=bool(self.can_bus.config.allow_can_fd),
                    )
            except CanValidationError as exc:
                return build_response(request=request, status=self._can_error_status(str(exc)), payload={"reason": str(exc)})
            with self._state_lock:
                try:
                    for frame in frames:
                        self.can_bus.send_from_stm(frame)
                except CanValidationError as exc:
                    return build_response(request=request, status=self._can_error_status(str(exc)), payload={"reason": str(exc)})
                status = self._can_status_locked()
                self.queue_status.can_tx_pending = int(status.get("tx_queue_depth", 0))
            return build_response(request=request, status=ResponseStatus.OK, payload={"accepted": len(frames), "can": status})
        if request.command_id == CommandId.GET_DATA_QUEUE_STATUS:
            with self._state_lock:
                self._generate_telemetry_locked()
                payload = self.queue_status.to_dict()
                payload["telemetry_pending"] = len(self.telemetry_queue)
                payload["can"] = self._can_status_locked()
            return build_response(request=request, status=ResponseStatus.OK, payload=payload)
        if request.command_id == CommandId.CLEAR_CAN_QUEUES:
            with self._state_lock:
                self.can_bus.clear()
                self.telemetry_queue = []
                self.queue_status.can_rx_pending = 0
                self.queue_status.can_tx_pending = 0
                self._update_irq_locked()
            return build_response(request=request, status=ResponseStatus.OK, payload=self.queue_status.to_dict())
        if request.command_id == CommandId.READ_TELEMETRY_BATCH:
            batch_size = int(payload.get("batch_size", 64))
            batch_size = max(1, min(batch_size, 512))
            with self._state_lock:
                self._generate_telemetry_locked()
                samples = self.telemetry_queue[:batch_size]
                self.telemetry_queue = self.telemetry_queue[batch_size:]
                queue_status = self.queue_status.to_dict()
                queue_status["telemetry_pending"] = len(self.telemetry_queue)
            return build_response(
                request=request,
                status=ResponseStatus.OK,
                payload={"samples": samples, "queue_status": queue_status},
            )
        return build_response(request=request, status=ResponseStatus.UNKNOWN_COMMAND, payload={})

    def _handle_service(self, request: SpiFrame, payload: dict) -> bytes:
        if request.command_id == CommandId.ENTER_BOOTLOADER:
            with self._state_lock:
                self.bootloader.enter()
                self.lifecycle_state = StmLifecycleState.BOOTLOADER
                self.app_running = False
                self.logging_active = False
            return build_response(request=request, status=ResponseStatus.OK, payload=self.bootloader.get_info())
        if request.command_id == CommandId.EXIT_BOOTLOADER:
            with self._state_lock:
                self.bootloader.exit()
                self._boot_application_locked()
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
                self._boot_application_locked()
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
        self.gpio.set_irq(bool(self.can_bus.status().get("rx_queue_depth", 0) or any(self.error_status.flags.values())))

    def _boot_application_locked(self) -> None:
        self.lifecycle_state = StmLifecycleState.BOOT_ROM
        self.app_running = False
        self.lifecycle_state = StmLifecycleState.APP_INIT
        self.lifecycle_state = StmLifecycleState.APP_RUNNING
        self.app_running = True
        self.boot_count += 1

    def _generate_telemetry_locked(self) -> None:
        now = time.monotonic()
        elapsed = max(0.0, now - self.telemetry_last_sample_s)
        if elapsed <= 0:
            return
        min_interval = min((1.0 / max(float(entry.get("rate_hz", 1.0)), 0.1)) for entry in self.telemetry_config)
        if elapsed < min_interval:
            return
        generated = 0
        self._update_simulated_adc_locked(now)
        for entry in self.telemetry_config:
            rate_hz = max(float(entry.get("rate_hz", 1.0)), 0.1)
            due = int(elapsed * rate_hz)
            due = max(0, min(due, self.telemetry_max_queue_depth))
            for _ in range(due):
                if len(self.telemetry_queue) >= self.telemetry_max_queue_depth:
                    self.queue_status.dropped_rx_frames += 1
                    break
                channel = str(entry.get("channel", ""))
                raw_value = float(self.adc_values.get(channel, 0.0))
                value = raw_value * float(entry.get("scale", 1.0)) + float(entry.get("offset", 0.0))
                self.telemetry_sequence += 1
                self.telemetry_queue.append(
                    {
                        "sequence": self.telemetry_sequence,
                        "timestamp_ms": int(time.time() * 1000),
                        "channel": channel,
                        "parameter": str(entry.get("parameter", "")),
                        "raw_value": raw_value,
                        "value": value,
                    }
                )
                generated += 1
        if generated:
            self.telemetry_last_sample_s = now

    def _update_simulated_adc_locked(self, now: float) -> None:
        elapsed = max(0.0, now - self.adc_sim_started_s)
        for channel, profile in self.adc_sim_profiles.items():
            if channel in self.adc_manual_overrides:
                continue
            period_s = max(float(profile.get("period_s", 1.0)), 0.1)
            phase = float(profile.get("phase", 0.0))
            angle = (elapsed / period_s) * math.tau + phase
            value = float(profile.get("base", 0.0)) + float(profile.get("amplitude", 0.0)) * math.sin(angle)
            self.adc_values[channel] = max(0.0, value)

    def _create_can_bus(self, config: Mapping[str, object], recorder: Optional[CanTrafficRecorder]) -> VirtualCanBus:
        bus_config = VirtualCanBusConfig(
            enabled=bool(config.get("enabled", True)),
            mode=str(config.get("mode", "virtual")),
            channel=str(config.get("channel", "vcan0")),
            routing_network=str(config.get("routing_network", config.get("network", config.get("default_network", "can0")))),
            frame_format=str(config.get("frame_format", "can_fd")),
            allow_classic_can=bool(config.get("allow_classic_can", True)),
            allow_can_fd=bool(config.get("allow_can_fd", True)),
            rx_queue_size=max(1, int(config.get("rx_queue_size", 256))),
            tx_queue_size=max(1, int(config.get("tx_queue_size", 256))),
            overflow_policy_rx=str(config.get("overflow_policy_rx", "drop_oldest")),
            overflow_policy_tx=str(config.get("overflow_policy_tx", "drop_newest")),
            loopback_enabled=bool(config.get("loopback_enabled", False)),
            config_id=str(config.get("config_id", "")),
        )
        bus = VirtualCanBus(bus_config, traffic_recorder=recorder)
        sim_node_config = config.get("sim_node") if isinstance(config.get("sim_node"), Mapping) else {}
        if sim_node_config and bool(sim_node_config.get("enabled", False)):
            bus.attach_node(VirtualCanNode.from_config(sim_node_config))
        return bus

    def _apply_can_routing_config(self, payload: Mapping[str, object]) -> dict:
        routing = build_routing_config_from_transport(payload)
        with self._state_lock:
            result = self.can_bus.apply_routing(routing)
            self.active_routing_config_hash = routing.config_hash
            return {
                "applied": True,
                "config_hash": routing.config_hash,
                "rx_routes": len(routing.rx_routes),
                "tx_allow": len(routing.tx_allow),
                **result,
            }

    def _can_status_locked(self) -> dict:
        status = self.can_bus.status()
        status["active_routing_config_hash"] = self.active_routing_config_hash
        return status

    def _can_error_status(self, reason: str) -> ResponseStatus:
        text = reason.lower()
        if "can disabled" in text:
            return ResponseStatus.CAN_DISABLED
        if "can fd disabled" in text:
            return ResponseStatus.CAN_FD_DISABLED
        if "classic can disabled" in text:
            return ResponseStatus.CLASSIC_CAN_DISABLED
        if "dlc" in text:
            return ResponseStatus.INVALID_DLC
        if "payload length" in text:
            return ResponseStatus.INVALID_PAYLOAD_LENGTH
        if "can id" in text:
            return ResponseStatus.INVALID_CAN_ID
        return ResponseStatus.ERROR
