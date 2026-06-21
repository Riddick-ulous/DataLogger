from __future__ import annotations

import json
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Deque, Optional

from spi_comm.can_types import CanFrame
from spi_comm.traffic_monitor import append_fifo_log_line


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class CanTrafficEvent:
    timestamp: str
    direction: str
    can_id: Optional[int] = None
    extended: bool = False
    fd_format: bool = False
    brs: bool = False
    esi: bool = False
    dlc: int = 0
    payload_length: int = 0
    data_hex: str = ""
    status: str = "ok"
    queue_depth: Optional[int] = None
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "direction": self.direction,
            "can_id": self.can_id,
            "extended": self.extended,
            "fd_format": self.fd_format,
            "brs": self.brs,
            "esi": self.esi,
            "dlc": self.dlc,
            "payload_length": self.payload_length,
            "data_hex": self.data_hex,
            "status": self.status,
            "queue_depth": self.queue_depth,
            "error": self.error,
        }


class CanTrafficRecorder:
    def __init__(
        self,
        *,
        log_dir: Optional[Path] = None,
        max_events: int = 300,
        max_lines: int = 1000,
        max_files: int = 5,
        max_bytes: int = 10 * 1024 * 1024,
        clear_on_start: bool = False,
    ) -> None:
        self.log_dir = log_dir
        self.max_lines = max_lines
        self.max_files = max_files
        self.max_bytes = max_bytes
        self._events: Deque[CanTrafficEvent] = deque(maxlen=max_events)
        self._lock = threading.Lock()
        if clear_on_start:
            self.clear(clear_logs=True)

    def record_frame(self, direction: str, frame: CanFrame, *, status: str = "ok", queue_depth: Optional[int] = None) -> None:
        event = CanTrafficEvent(
            timestamp=_utc_now(),
            direction=direction,
            can_id=int(frame.can_id),
            extended=bool(frame.extended),
            fd_format=bool(frame.fd_format),
            brs=bool(frame.brs),
            esi=bool(frame.esi),
            dlc=int(frame.dlc),
            payload_length=len(frame.data),
            data_hex=frame.data.hex(),
            status=status,
            queue_depth=queue_depth,
        )
        self._store(event)

    def record_error(
        self,
        direction: str,
        error: str,
        *,
        frame: Optional[CanFrame] = None,
        queue_depth: Optional[int] = None,
        status: str = "error",
    ) -> None:
        if frame is None:
            event = CanTrafficEvent(timestamp=_utc_now(), direction=direction, status=status, queue_depth=queue_depth, error=error)
        else:
            event = CanTrafficEvent(
                timestamp=_utc_now(),
                direction=direction,
                can_id=int(frame.can_id),
                extended=bool(frame.extended),
                fd_format=bool(frame.fd_format),
                brs=bool(frame.brs),
                esi=bool(frame.esi),
                dlc=int(frame.dlc),
                payload_length=len(frame.data),
                data_hex=frame.data.hex(),
                status=status,
                queue_depth=queue_depth,
                error=error,
            )
        self._store(event)

    def recent_events(self, limit: int = 100) -> list[dict]:
        with self._lock:
            return [event.to_dict() for event in list(self._events)[-max(1, limit) :]]

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "events": len(self._events),
                "last_event": self._events[-1].to_dict() if self._events else None,
                "last_error": next((event.error for event in reversed(self._events) if event.error), ""),
            }

    def clear(self, *, clear_logs: bool = False) -> None:
        with self._lock:
            self._events.clear()
        if clear_logs and self.log_dir:
            path = self.log_dir / "can0.log"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")

    def _store(self, event: CanTrafficEvent) -> None:
        with self._lock:
            self._events.append(event)
        if self.log_dir:
            append_fifo_log_line(
                self.log_dir / "can0.log",
                json.dumps(event.to_dict(), separators=(",", ":")),
                max_lines=self.max_lines,
                max_files=self.max_files,
                max_bytes=self.max_bytes,
            )
