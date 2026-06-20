from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class StmTelemetryBridge:
    """Drain STM telemetry batches over SPI1_DATA and publish device state."""

    data_client: object
    device_root: Path
    interval_s: float = 0.05
    batch_size: int = 128
    state_filename: str = "stm_telemetry.json"
    _stop_event: threading.Event = field(init=False, default_factory=threading.Event, repr=False)
    _thread: Optional[threading.Thread] = field(init=False, default=None, repr=False)
    _lock: threading.Lock = field(init=False, default_factory=threading.Lock, repr=False)
    _snapshot: dict = field(init=False, default_factory=dict, repr=False)
    _batch_count: int = field(init=False, default=0, repr=False)
    _sample_count: int = field(init=False, default=0, repr=False)
    _last_error: str = field(init=False, default="", repr=False)

    @property
    def state_path(self) -> Path:
        return self.device_root / "state" / self.state_filename

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="stm_telemetry_bridge", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=max(self.interval_s * 2.0, 1.0))

    def drain_once(self) -> dict:
        response = self.data_client.read_telemetry_batch(self.batch_size)  # type: ignore[attr-defined]
        samples = response.get("samples", [])
        latest_by_param = {}
        latest_by_channel = {}
        for sample in samples:
            parameter = str(sample.get("parameter", ""))
            channel = str(sample.get("channel", ""))
            if parameter:
                latest_by_param[parameter] = float(sample.get("value", 0.0))
            if channel:
                latest_by_channel[channel] = {
                    "parameter": parameter,
                    "raw_value": float(sample.get("raw_value", 0.0)),
                    "value": float(sample.get("value", 0.0)),
                    "sequence": int(sample.get("sequence", 0)),
                    "timestamp_ms": int(sample.get("timestamp_ms", 0)),
                }
        with self._lock:
            if not latest_by_param and self._snapshot:
                latest_by_param = dict(self._snapshot.get("parameters") or {})
            if not latest_by_channel and self._snapshot:
                latest_by_channel = dict(self._snapshot.get("channels") or {})
            self._batch_count += 1
            self._sample_count += len(samples)
            snapshot = {
                "enabled": True,
                "source": "spi1_data.read_telemetry_batch",
                "updated": _utc_now_iso(),
                "drain_interval_s": self.interval_s,
                "batch_size": self.batch_size,
                "batch_count": self._batch_count,
                "sample_count": self._sample_count,
                "last_batch_samples": len(samples),
                "last_error": "",
                "queue_status": response.get("queue_status", {}),
                "channels": latest_by_channel,
                "parameters": latest_by_param,
            }
            self._last_error = ""
            self._snapshot = snapshot
        self._write_snapshot(snapshot)
        return snapshot

    def snapshot(self) -> dict:
        with self._lock:
            if self._snapshot:
                return dict(self._snapshot)
            return {
                "enabled": True,
                "source": "spi1_data.read_telemetry_batch",
                "updated": "",
                "drain_interval_s": self.interval_s,
                "batch_size": self.batch_size,
                "batch_count": self._batch_count,
                "sample_count": self._sample_count,
                "last_error": self._last_error,
                "queue_status": {},
                "channels": {},
                "parameters": {},
            }

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.drain_once()
            except Exception as exc:
                self._record_error(str(exc))
            self._stop_event.wait(max(self.interval_s, 0.01))

    def _record_error(self, message: str) -> None:
        with self._lock:
            self._last_error = message
            base = dict(self._snapshot) if self._snapshot else {
                "enabled": True,
                "source": "spi1_data.read_telemetry_batch",
                "drain_interval_s": self.interval_s,
                "batch_size": self.batch_size,
                "batch_count": self._batch_count,
                "sample_count": self._sample_count,
                "queue_status": {},
                "channels": {},
                "parameters": {},
            }
            snapshot = {
                **base,
                "updated": _utc_now_iso(),
                "last_error": message,
            }
            self._snapshot = snapshot
        self._write_snapshot(snapshot)

    def _write_snapshot(self, snapshot: dict) -> None:
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
        except Exception:
            pass
