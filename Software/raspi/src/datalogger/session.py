from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Literal, Optional

from .config import ChannelDefinition, LogConfiguration
from .metadata import MetadataTable
from .pi.registry import PI_DEVICE_ID
from .pi.runtime import LoggingFrame, LoggingRuntime
from .pi.userspace import UserSpace, initialize_default_userspace
from .storage.log_writer import BinaryLogWriter
from .transport import MockSpiBackend, SpiBridge, SpiBackend, SpiSettings


@dataclass
class SessionSettings:
    log_directory: Path = Path("logs")
    base_name: str = "session"
    metadata_export: Path = Path("project_variables.json")
    spi_settings: SpiSettings = field(default_factory=SpiSettings)
    spi_backend: Optional[SpiBackend] = None


@dataclass
class SessionStatus:
    frames_written: int
    current_logfile: Optional[Path]

    def format_human(self) -> str:
        target = self.current_logfile or Path("<none>")
        return f"frames: {self.frames_written} | file: {target}"


@dataclass(frozen=True)
class _ChannelBinding:
    definition: ChannelDefinition
    source: Literal["spi", "pi"]


@dataclass(frozen=True)
class _ChannelLayout:
    binding: _ChannelBinding
    slot_count: int
    byte_count: int


class LoggingSession:
    def __init__(self, settings: SessionSettings | None = None) -> None:
        self.settings = settings or SessionSettings()
        backend = self.settings.spi_backend
        self.transport = SpiBridge(self.settings.spi_settings, backend=backend)
        self.metadata: Optional[MetadataTable] = None
        self.writer: Optional[BinaryLogWriter] = None
        self.current_logfile: Optional[Path] = None
        self._frames_written = 0
        self._prepared = False
        self._config: Optional[LogConfiguration] = None
        self._running = False

        self._channel_plan: List[_ChannelBinding] = []
        self._channel_layouts: List[_ChannelLayout] = []
        self._pi_runtime: Optional[LoggingRuntime] = None
        self._pi_frame_queue: List[LoggingFrame] = []
        self._pi_max_slots: int = 0
        self._spi_request_bytes: int = 0
        self._active_send_rate: Optional[int] = None
        self._userspace: Optional[UserSpace] = None

    def prepare(self, config: LogConfiguration) -> None:
        if not config.channels:
            raise ValueError("log configuration has no channels")
        self._config = config
        self.metadata = MetadataTable.from_log_configuration(config)
        self._export_metadata(self.metadata)
        self.writer = BinaryLogWriter(self.metadata, self.settings.log_directory, self.settings.base_name)
        self._frames_written = 0

        self._configure_channel_plan(config)
        self._set_channel_layout(None)

        self._prepared = True

    def _configure_channel_plan(self, config: LogConfiguration) -> None:
        self._channel_plan = []
        pi_channels: List[ChannelDefinition] = []
        spi_channels_present = False

        for channel in config.channels:
            if self._is_pi_channel(channel):
                self._channel_plan.append(_ChannelBinding(channel, "pi"))
                pi_channels.append(channel)
            else:
                self._channel_plan.append(_ChannelBinding(channel, "spi"))
                spi_channels_present = True

        if pi_channels:
            self._userspace = initialize_default_userspace()
            pi_config = LogConfiguration(base_name=config.base_name, channels=list(pi_channels))
            self._pi_runtime = LoggingRuntime(pi_config)
        else:
            self._pi_runtime = None
            self._userspace = None
        self._pi_frame_queue = []

        if not spi_channels_present:
            self._spi_request_bytes = 0

    def _export_metadata(self, metadata: MetadataTable) -> None:
        payload = metadata.to_json_dict()
        path = self.settings.metadata_export
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2))

    def start(self) -> None:
        if not self._prepared:
            raise RuntimeError("session not prepared")
        self.transport.open()
        if self.writer is None:
            raise RuntimeError("writer not available")
        self.current_logfile = self.writer.open()
        try:
            self.transport.send_command(0x02)
        except RuntimeError:
            # transport may not support command if no STM backend is available
            pass
        self._pi_frame_queue = []
        if self._userspace is not None:
            self._userspace.tick()
        self._running = True

    def pump_once(self, request_bytes: int, delta_ms: int | None = None) -> None:
        if self.writer is None:
            raise RuntimeError("writer not opened")

        spi_payload = b""
        if request_bytes > 0:
            spi_payload = self.transport.read_block(request_bytes)

        payload = self._compose_payload(spi_payload, delta_ms)
        if payload:
            self.writer.write_frame(payload)
            self._frames_written += 1

    def run(self, *, send_rate_hz: int = 50, duration: Optional[float] = None) -> None:
        if not self._running:
            raise RuntimeError("session not started")
        if self.writer is None:
            raise RuntimeError("writer not opened")
        if duration is not None and duration <= 0:
            return

        request_bytes = self._compute_request_bytes(send_rate_hz)
        interval = 1.0 / send_rate_hz
        start_time = time.monotonic()
        next_tick = start_time
        last_tick_ns = time.monotonic_ns()

        while True:
            if duration is not None and (time.monotonic() - start_time) >= duration:
                break

            now_ns = time.monotonic_ns()
            delta_ms = max(0, (now_ns - last_tick_ns) // 1_000_000)
            last_tick_ns = now_ns

            self.pump_once(request_bytes, delta_ms)

            next_tick += interval
            delay = next_tick - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_tick = time.monotonic()

    def stop(self) -> None:
        try:
            self.transport.send_command(0x03)
        except RuntimeError:
            pass
        if self.writer is not None:
            self.writer.close()
        self.transport.close()
        self._running = False
        self._prepared = False
        self._pi_frame_queue.clear()
        self._active_send_rate = None

    def inspect_status(self) -> SessionStatus:
        return SessionStatus(frames_written=self._frames_written, current_logfile=self.current_logfile)

    def _require_config(self) -> LogConfiguration:
        if self._config is None:
            raise RuntimeError("no log configuration prepared")
        return self._config

    def _compute_request_bytes(self, send_rate_hz: int) -> int:
        if send_rate_hz <= 0:
            raise ValueError("send_rate_hz must be positive")
        if not self._channel_plan:
            raise RuntimeError("no channel plan configured")

        self._set_channel_layout(send_rate_hz)
        self._active_send_rate = send_rate_hz
        return self._spi_request_bytes

    def _set_channel_layout(self, send_rate_hz: Optional[int]) -> None:
        if not self._channel_plan:
            self._channel_layouts = []
            self._spi_request_bytes = 0
            self._pi_max_slots = 0
            return

        layouts: List[_ChannelLayout] = []
        for binding in self._channel_plan:
            if binding.source == "pi":
                slots = 1
            else:
                slots = self._slots_per_packet(binding.definition, send_rate_hz)
            byte_count = binding.definition.dlc_bytes * slots
            layouts.append(_ChannelLayout(binding=binding, slot_count=slots, byte_count=byte_count))

        self._channel_layouts = layouts
        self._spi_request_bytes = sum(layout.byte_count for layout in layouts if layout.binding.source == "spi")
        self._pi_max_slots = max((layout.slot_count for layout in layouts if layout.binding.source == "pi"), default=0)

    def _compose_payload(self, spi_payload: bytes, delta_ms: int | None) -> bytes:
        if not self._channel_layouts:
            return spi_payload

        pi_slots = self._prepare_pi_slots(delta_ms) if self._pi_runtime else []

        combined = bytearray()
        spi_cursor = 0
        for layout in self._channel_layouts:
            if layout.binding.source == "spi":
                width = layout.byte_count
                segment = spi_payload[spi_cursor: spi_cursor + width]
                if len(segment) < width:
                    segment = segment + bytes(width - len(segment))
                combined.extend(segment)
                spi_cursor += width
            else:
                channel_id = layout.binding.definition.channel_id
                segment = bytearray()
                for slot_index in range(layout.slot_count):
                    value = 0
                    if slot_index < len(pi_slots):
                        value = pi_slots[slot_index].get(channel_id, 0)
                    segment.extend(self._encode_value(layout.binding.definition, value))
                combined.extend(segment)
        return bytes(combined)

    def _prepare_pi_slots(self, delta_ms: int | None) -> List[dict[int, int]]:
        assert self._pi_runtime is not None

        if self._userspace is not None:
            self._userspace.tick()

        if delta_ms is not None and delta_ms > 0:
            self._pi_frame_queue.extend(self._pi_runtime.tick(delta_ms))

        needed = max(self._pi_max_slots, 1)
        while len(self._pi_frame_queue) < needed:
            self._pi_frame_queue.append(self._pi_runtime.collect_once())

        slots: List[dict[int, int]] = []
        for index in range(needed):
            frame = self._pi_frame_queue[index]
            slots.append({active.definition.channel_id: int(value) for active, value in frame.channel_data})

        del self._pi_frame_queue[:needed]
        if len(self._pi_frame_queue) > self._pi_max_slots:
            self._pi_frame_queue = self._pi_frame_queue[-self._pi_max_slots :]

        return slots

    @staticmethod
    def _encode_value(definition: ChannelDefinition, value: int) -> bytes:
        width = max(1, definition.dlc_bytes)
        mask = (1 << (width * 8)) - 1
        encoded = int(value) & mask
        return encoded.to_bytes(width, "little", signed=False)

    @staticmethod
    def _slots_per_packet(definition: ChannelDefinition, send_rate_hz: Optional[int]) -> int:
        if send_rate_hz is None or send_rate_hz <= 0:
            return 1
        rate = max(definition.rate_hz, 1)
        slots = rate // send_rate_hz
        return max(slots, 1)

    @staticmethod
    def _is_pi_channel(channel: ChannelDefinition) -> bool:
        device = (channel.device or "").lower()
        pi_tokens = {"pi", "raspberry-pi", PI_DEVICE_ID.lower()}
        if device in pi_tokens:
            return True
        if channel.path:
            prefix = channel.path.split(".")[0].lower()
            if prefix in pi_tokens:
                return True
        return False


__all__ = ["LoggingSession", "SessionSettings", "SessionStatus"]






