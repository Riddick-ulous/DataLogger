from __future__ import annotations

import threading
import time
from typing import Mapping, Optional

from .message_lookup import CanMessageLookup, build_message_lookup
from .parameter_store import CanParameterStore
from .signal_decoder import decode_can_frame


class CanRuntimeBridge:
    def __init__(
        self,
        data_client,
        signal_catalog: Mapping[str, object],
        can_config: Mapping[str, object],
        *,
        state_path=None,
        poll_interval_s: float = 0.1,
        network: str = "can0",
    ) -> None:
        self.data_client = data_client
        self.signal_catalog = signal_catalog
        self.can_config = can_config
        self.network = str(network)
        can_root = can_config.get("can") or {}
        runtime_cfg = can_root.get("runtime") or {}
        self.accept_unknown_frames = bool(runtime_cfg.get("accept_unknown_frames", False))
        self.log_unknown_frames = bool(runtime_cfg.get("log_unknown_frames", True))
        self.lookup: CanMessageLookup = build_message_lookup(signal_catalog)
        self.store = CanParameterStore(
            state_path=state_path,
            default_timeout_ms=int(runtime_cfg.get("default_rx_timeout_ms", 500)),
            missing_value_policy=str(runtime_cfg.get("missing_value_policy", "mark_invalid")),
            invalid_value_policy=str(runtime_cfg.get("invalid_value_policy", "mark_invalid")),
        )
        self.poll_interval_s = max(float(poll_interval_s), 0.01)
        self.batch_size = max(1, int(can_root.get("batch_size", 32) or 32))
        self._thread = threading.Thread(target=self._run_loop, name="can_runtime_bridge", daemon=True)
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self.frames_received = 0
        self.frames_decoded = 0
        self.unknown_frames = 0
        self.decode_errors = 0
        self.signals_updated = 0
        self.last_frame_time = 0.0
        self.last_error = ""

    def start(self) -> None:
        if self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="can_runtime_bridge", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread.is_alive():
            self._thread.join(timeout=max(self.poll_interval_s * 2.0, 1.0))

    def process_once(self, batch_size: int = 16) -> dict:
        try:
            response = self.data_client.read_can_rx_batch(batch_size=max(1, int(batch_size or self.batch_size)))
        except Exception as exc:
            with self._lock:
                self.last_error = str(exc)
                self.decode_errors += 1
            return self.snapshot()
        frames = response.get("frames", []) or []
        now = time.time()
        with self._lock:
            for frame in frames:
                self.frames_received += 1
                message = self.lookup.find(
                    self.network,
                    int(frame.get("can_id", frame.get("arbitration_id", 0))),
                    bool(frame.get("extended", frame.get("is_extended_id", False))),
                    bool(frame.get("fd_format", False)),
                )
                if message is None:
                    self.unknown_frames += 1
                    if self.log_unknown_frames:
                        self.last_error = f"unknown frame 0x{int(frame.get('can_id', 0)):X}"
                    continue
                try:
                    decoded = decode_can_frame(
                        type("FrameProxy", (), {
                            "can_id": int(frame.get("can_id", 0)),
                            "data": bytes.fromhex(str(frame.get("data_hex", ""))),
                            "extended": bool(frame.get("extended", False)),
                            "fd_format": bool(frame.get("fd_format", False)),
                        })(),
                        message,
                        timestamp=now,
                    )
                    self.frames_decoded += 1
                except Exception as exc:
                    self.decode_errors += 1
                    self.last_error = str(exc)
                    continue
                for signal in decoded:
                    self.store.update(signal)
                    self.signals_updated += 1
                self.last_frame_time = now
        return self.snapshot()

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "frames_received": self.frames_received,
                "frames_decoded": self.frames_decoded,
                "unknown_frames": self.unknown_frames,
                "decode_errors": self.decode_errors,
                "signals_updated": self.signals_updated,
                "last_frame_time": self.last_frame_time,
                "last_error": self.last_error,
                "parameters": self.store.snapshot(now=time.time()),
            }

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self.process_once(batch_size=self.batch_size)
            self._stop_event.wait(self.poll_interval_s)
