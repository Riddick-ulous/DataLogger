from __future__ import annotations

import json
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Deque, Dict, Optional

from spi_comm.spi_protocol import SpiBusId, SpiProtocolError, decode_frame


DEFAULT_SPI_BUS_SETTINGS: Dict[str, Dict[str, object]] = {
    "SPI0_CONTROL": {
        "device": "/dev/spidev0.0",
        "speed_hz": 1_000_000,
        "mode": 0,
        "bits_per_word": 8,
        "bit_order": "msb",
        "cs_polarity": "active_low",
    },
    "SPI1_DATA": {
        "device": "/dev/spidev0.1",
        "speed_hz": 8_000_000,
        "mode": 0,
        "bits_per_word": 8,
        "bit_order": "msb",
        "cs_polarity": "active_low",
    },
    "SPI2_SERVICE": {
        "device": "/dev/spidev0.2",
        "speed_hz": 1_000_000,
        "mode": 0,
        "bits_per_word": 8,
        "bit_order": "msb",
        "cs_polarity": "active_low",
    },
}


def default_spi_bus_settings() -> Dict[str, Dict[str, object]]:
    return {bus: dict(settings) for bus, settings in DEFAULT_SPI_BUS_SETTINGS.items()}


@dataclass
class SpiTrafficEvent:
    timestamp: str
    bus: str
    direction: str
    sequence_number: Optional[int] = None
    command: str = ""
    status: str = ""
    payload_length: int = 0
    packet_length: int = 0
    latency_ms: Optional[float] = None
    error: str = ""
    raw_hex: str = ""

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "bus": self.bus,
            "direction": self.direction,
            "sequence_number": self.sequence_number,
            "command": self.command,
            "status": self.status,
            "payload_length": self.payload_length,
            "packet_length": self.packet_length,
            "latency_ms": self.latency_ms,
            "error": self.error,
            "raw_hex": self.raw_hex,
        }


class SpiTrafficRecorder:
    def __init__(
        self,
        *,
        log_dir: Optional[Path] = None,
        max_events: int = 200,
        max_lines: int = 1000,
        max_files: int = 10,
        max_bytes: int = 1024 * 1024,
        clear_on_start: bool = False,
        raw_hex_chars: int = 256,
        bus_settings: Optional[Dict[str, Dict[str, object]]] = None,
        load_window_s: float = 1.0,
    ) -> None:
        self.log_dir = log_dir
        self.max_lines = max_lines
        self.max_files = max_files
        self.max_bytes = max_bytes
        self.raw_hex_chars = raw_hex_chars
        self.load_window_s = max(float(load_window_s), 0.1)
        self.bus_settings = self._merge_bus_settings(bus_settings)
        self._events: Deque[SpiTrafficEvent] = deque(maxlen=max_events)
        self._wire_samples: Deque[tuple[float, str, int]] = deque()
        self._lock = threading.Lock()
        self._counters: Dict[str, Dict[str, int]] = {
            bus.name: {"tx": 0, "rx": 0, "error": 0, "bytes": 0} for bus in SpiBusId
        }
        self._last_event_monotonic: Dict[str, float] = {}
        self._last_error_by_bus: Dict[str, str] = {bus.name: "" for bus in SpiBusId}
        self._last_error = ""
        if clear_on_start:
            self.clear(clear_logs=True)

    def record_packet(
        self,
        bus: SpiBusId,
        direction: str,
        packet: bytes,
        *,
        latency_ms: Optional[float] = None,
        error: str = "",
    ) -> None:
        event = self._event_from_packet(bus, direction, packet, latency_ms=latency_ms, error=error)
        self._store(event)

    def record_error(
        self,
        bus: SpiBusId,
        direction: str,
        error: str,
        *,
        packet: bytes = b"",
        latency_ms: Optional[float] = None,
    ) -> None:
        event = self._event_from_packet(bus, direction, packet, latency_ms=latency_ms, error=error)
        self._store(event)

    def snapshot(self) -> dict:
        with self._lock:
            now = time.monotonic()
            self._prune_wire_samples(now)
            last_event = self._events[-1].to_dict() if self._events else None
            return {
                "counters": {bus: dict(values) for bus, values in self._counters.items()},
                "settings": {bus: dict(values) for bus, values in self.bus_settings.items()},
                "health": self._health_snapshot_locked(now),
                "last_event": last_event,
                "last_error": self._last_error,
            }

    def recent_events(self, limit: int = 50) -> list[dict]:
        with self._lock:
            return [event.to_dict() for event in list(self._events)[-limit:]]

    def clear(self, *, clear_logs: bool = False) -> None:
        with self._lock:
            self._events.clear()
            self._wire_samples.clear()
            self._counters = {bus.name: {"tx": 0, "rx": 0, "error": 0, "bytes": 0} for bus in SpiBusId}
            self._last_event_monotonic.clear()
            self._last_error_by_bus = {bus.name: "" for bus in SpiBusId}
            self._last_error = ""
        if clear_logs and self.log_dir:
            self._clear_log_files()

    def _event_from_packet(
        self,
        bus: SpiBusId,
        direction: str,
        packet: bytes,
        *,
        latency_ms: Optional[float],
        error: str,
    ) -> SpiTrafficEvent:
        command = ""
        status = ""
        sequence_number = None
        packet_length = len(packet)
        payload_length = len(packet)
        if packet:
            try:
                frame = decode_frame(packet)
                command = frame.command_id.name
                status = frame.response_status.name if frame.response_status is not None else ""
                sequence_number = int(frame.sequence_number)
                payload_length = int(frame.payload_length)
            except SpiProtocolError as exc:
                error = error or str(exc)
            except Exception as exc:
                error = error or f"decode failed: {exc}"
        raw_hex = packet.hex()
        if self.raw_hex_chars > 0 and len(raw_hex) > self.raw_hex_chars:
            raw_hex = raw_hex[: self.raw_hex_chars] + "..."
        return SpiTrafficEvent(
            timestamp=datetime.now(timezone.utc).isoformat(),
            bus=bus.name,
            direction=direction,
            sequence_number=sequence_number,
            command=command,
            status=status,
            payload_length=payload_length,
            packet_length=packet_length,
            latency_ms=latency_ms,
            error=error,
            raw_hex=raw_hex,
        )

    def _store(self, event: SpiTrafficEvent) -> None:
        now = time.monotonic()
        with self._lock:
            self._events.append(event)
            bus_counts = self._counters.setdefault(event.bus, {"tx": 0, "rx": 0, "error": 0, "bytes": 0})
            if event.direction in {"tx", "rx"}:
                bus_counts[event.direction] += 1
                bus_counts["bytes"] += max(int(event.packet_length), 0)
                if event.packet_length > 0:
                    self._wire_samples.append((now, event.bus, int(event.packet_length)))
                    self._last_event_monotonic[event.bus] = now
            if event.error or event.direction == "error":
                bus_counts["error"] += 1
                self._last_error_by_bus[event.bus] = event.error
                self._last_error = event.error
            self._prune_wire_samples(now)
        self._append_log(event)

    def _merge_bus_settings(self, bus_settings: Optional[Dict[str, Dict[str, object]]]) -> Dict[str, Dict[str, object]]:
        merged = default_spi_bus_settings()
        if not bus_settings:
            return merged
        for bus in SpiBusId:
            update = bus_settings.get(bus.name) or {}
            merged[bus.name] = {**merged[bus.name], **update}
        return merged

    def _prune_wire_samples(self, now: float) -> None:
        cutoff = now - self.load_window_s
        while self._wire_samples and self._wire_samples[0][0] < cutoff:
            self._wire_samples.popleft()

    def _health_snapshot_locked(self, now: float) -> Dict[str, dict]:
        health: Dict[str, dict] = {}
        for bus in SpiBusId:
            bus_name = bus.name
            settings = self.bus_settings.get(bus_name, {})
            speed_hz = int(settings.get("speed_hz") or 0)
            window_bytes = sum(sample_bytes for _, sample_bus, sample_bytes in self._wire_samples if sample_bus == bus_name)
            wire_bits = window_bytes * 8
            data_rate_kbps = (window_bytes / self.load_window_s) / 1024.0
            load_percent = (wire_bits / (speed_hz * self.load_window_s) * 100.0) if speed_hz > 0 else 0.0
            counters = self._counters.get(bus_name, {})
            total_events = int(counters.get("tx", 0)) + int(counters.get("rx", 0)) + int(counters.get("error", 0))
            error_rate = (int(counters.get("error", 0)) / total_events * 100.0) if total_events > 0 else 0.0
            last_at = self._last_event_monotonic.get(bus_name)
            health[bus_name] = {
                "bus_load_percent": round(load_percent, 3),
                "data_rate_kbps": round(data_rate_kbps, 3),
                "window_s": self.load_window_s,
                "wire_bits_window": wire_bits,
                "last_event_age_s": round(max(now - last_at, 0.0), 3) if last_at is not None else None,
                "error_rate_percent": round(error_rate, 3),
                "last_error": self._last_error_by_bus.get(bus_name, ""),
                "load_basis": "recorded tx/rx frame bytes over rolling window",
            }
        return health

    def _append_log(self, event: SpiTrafficEvent) -> None:
        if not self.log_dir:
            return
        filename = f"{event.bus.lower()}.log"
        append_fifo_log_line(
            self.log_dir / filename,
            json.dumps(event.to_dict(), separators=(",", ":")),
            max_lines=self.max_lines,
            max_files=self.max_files,
            max_bytes=self.max_bytes,
        )

    def _clear_log_files(self) -> None:
        for bus in SpiBusId:
            path = self.log_dir / f"{bus.name.lower()}.log"
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("", encoding="utf-8")
            except Exception:
                pass


_LOG_LOCK = threading.Lock()


def append_fifo_log_line(
    path: Path,
    line: str,
    *,
    max_lines: int = 1000,
    max_files: int = 10,
    max_bytes: int = 1024 * 1024,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_line = line.rstrip("\n")
    with _LOG_LOCK:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except Exception:
            lines = []
        lines.append(safe_line)
        size_after_append = sum(len(item.encode("utf-8")) + 1 for item in lines)
        if (max_lines > 0 and len(lines) > max_lines) or (max_bytes > 0 and size_after_append > max_bytes):
            _rotate_log(path, max_files=max_files)
            lines = lines[-max_lines:]
        path.write_text(("\n".join(lines) + "\n") if lines else "", encoding="utf-8")


def _rotate_log(path: Path, *, max_files: int = 10) -> None:
    if not path.exists():
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive = path.with_name(f"{path.stem}_{stamp}{path.suffix}")
    try:
        path.replace(archive)
    except Exception:
        return
    if max_files <= 0:
        return
    archives = sorted(path.parent.glob(f"{path.stem}_*{path.suffix}"), key=lambda item: item.stat().st_mtime, reverse=True)
    for stale in archives[max_files:]:
        try:
            stale.unlink()
        except Exception:
            pass
