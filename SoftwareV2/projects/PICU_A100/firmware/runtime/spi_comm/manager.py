from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, Mapping, Optional

from spi_comm.can_monitoring import CanTrafficRecorder
from spi_comm.can_types import CanFrame
from spi_comm.factory import SpiCommContext, create_spi_comm_context
from spi_comm.status_store import save_stm_status
from spi_comm.telemetry_bridge import StmTelemetryBridge
from spi_comm.traffic_monitor import SpiTrafficRecorder

LOGGER = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class SpiCommManager:
    context: SpiCommContext
    simulation_mode: bool = False
    heartbeat_interval_s: float = 1.0
    boot_timeout_s: float = 2.0
    enabled: bool = True
    device_root: Optional[Path] = None
    telemetry_bridge: Optional[StmTelemetryBridge] = None
    telemetry_config: Optional[dict] = None
    can_config: Optional[dict] = None
    _stop_event: threading.Event = field(init=False, default_factory=threading.Event, repr=False)
    _heartbeat_thread: Optional[threading.Thread] = field(init=False, default=None, repr=False)
    _state_lock: threading.Lock = field(init=False, default_factory=threading.Lock, repr=False)
    _started_at: str = field(init=False, default="", repr=False)
    _last_status: dict = field(init=False, default_factory=dict, repr=False)
    _last_heartbeat_at: str = field(init=False, default="", repr=False)
    _last_heartbeat_error: str = field(init=False, default="", repr=False)
    _heartbeat_count: int = field(init=False, default=0, repr=False)

    def start(self) -> dict:
        self._started_at = _utc_now_iso()
        self._stop_event.clear()
        if self.context.simulator:
            self.context.reset_stm()
        try:
            self.context.control.write_gpio(rpi_ready_to_stm=True)
        except Exception as exc:
            LOGGER.debug("STM ready GPIO write failed during startup: %s", exc)
        status = self.wait_for_application(timeout_s=self.boot_timeout_s)
        with self._state_lock:
            self._last_status = status
            self._last_heartbeat_error = ""
        self._write_status_snapshot()
        if self.telemetry_bridge:
            try:
                if self.telemetry_config:
                    self.context.control.set_telemetry_config(self.telemetry_config)
                    if self.context.simulator:
                        self.context.simulator.set_adc_values({})
                self.telemetry_bridge.drain_once()
                self.telemetry_bridge.start()
            except Exception as exc:
                LOGGER.warning("STM telemetry bridge startup failed: %s", exc)
        self._start_heartbeat_thread()
        LOGGER.info("SPI communication manager started")
        return status

    def close(self) -> None:
        self._stop_event.set()
        if self.telemetry_bridge:
            self.telemetry_bridge.stop()
        if self._heartbeat_thread and self._heartbeat_thread.is_alive():
            self._heartbeat_thread.join(timeout=max(self.heartbeat_interval_s * 2.0, 1.0))
        self.context.close()
        self._write_status_snapshot()
        LOGGER.info("SPI communication manager stopped")

    def wait_for_application(self, timeout_s: float = 2.0) -> dict:
        deadline = time.monotonic() + timeout_s
        last_status = {}
        while time.monotonic() <= deadline:
            last_status = self.context.control.get_status()
            state = str(last_status.get("state", ""))
            if last_status.get("app_running") or last_status.get("boot_mode"):
                return last_status
            LOGGER.debug("Waiting for STM application, state=%s", state)
            time.sleep(0.05)
        raise TimeoutError("STM application did not become ready in %.2fs" % timeout_s)

    def status_snapshot(self) -> dict:
        with self._state_lock:
            heartbeat_age_s = None
            if self._last_heartbeat_at:
                try:
                    last = datetime.fromisoformat(self._last_heartbeat_at)
                    heartbeat_age_s = max(0.0, (datetime.now(timezone.utc) - last).total_seconds())
                except ValueError:
                    heartbeat_age_s = None
            return {
                "enabled": self.enabled,
                "simulation_mode": self.simulation_mode,
                "started_at": self._started_at,
                "heartbeat_running": bool(self._heartbeat_thread and self._heartbeat_thread.is_alive()),
                "heartbeat_interval_s": self.heartbeat_interval_s,
                "heartbeat_count": self._heartbeat_count,
                "last_heartbeat_at": self._last_heartbeat_at,
                "last_heartbeat_age_s": heartbeat_age_s,
                "last_heartbeat_error": self._last_heartbeat_error,
                "last_status": dict(self._last_status),
                "traffic": self.context.traffic_recorder.snapshot() if self.context.traffic_recorder else {},
                "can": self._can_status_snapshot(),
                "can_traffic": self.context.can_traffic_recorder.snapshot() if self.context.can_traffic_recorder else {},
                "telemetry": self.telemetry_bridge.snapshot() if self.telemetry_bridge else {},
            }

    def set_simulated_adc_values(self, values: Mapping[str, float]) -> dict:
        if not self.context.simulator:
            raise RuntimeError("STM ADC simulation is only available with the STM simulator")
        adc_values = self.context.simulator.set_adc_values(values)
        if self.telemetry_bridge:
            self.telemetry_bridge.drain_once()
        self._write_status_snapshot()
        return adc_values

    def can_status(self) -> dict:
        try:
            return self.context.control.get_can_status()
        except Exception:
            if self.context.simulator:
                return self.context.simulator.get_can_status()
            raise

    def can_events(self, *, limit: int = 100) -> list[dict]:
        recorder = self.context.can_traffic_recorder
        if recorder is None:
            raise RuntimeError("CAN monitor is disabled")
        return recorder.recent_events(limit=limit)

    def clear_can_events(self, *, clear_logs: bool = True) -> dict:
        recorder = self.context.can_traffic_recorder
        if recorder is None:
            raise RuntimeError("CAN monitor is disabled")
        recorder.clear(clear_logs=clear_logs)
        self._write_status_snapshot()
        return {"cleared": True, "logs_cleared": clear_logs, "can_traffic": recorder.snapshot()}

    def inject_can_rx_frame(self, frame: CanFrame) -> dict:
        if not self.context.simulator:
            raise RuntimeError("CAN RX injection is only available with the STM simulator")
        result = self.context.simulator.inject_can_rx_frame(frame)
        self._write_status_snapshot()
        return result

    def send_can_tx_frame(self, frame: CanFrame) -> dict:
        result = self.context.data.write_can_tx_batch([frame])
        self._write_status_snapshot()
        return result

    def _start_heartbeat_thread(self) -> None:
        if self._heartbeat_thread and self._heartbeat_thread.is_alive():
            return
        self._heartbeat_thread = threading.Thread(target=self._heartbeat_loop, name="spi_comm_heartbeat", daemon=True)
        self._heartbeat_thread.start()

    def _heartbeat_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                response = self.context.control.heartbeat()
                now = _utc_now_iso()
                try:
                    status = self.context.control.get_status()
                except Exception:
                    status = {}
                with self._state_lock:
                    self._heartbeat_count += 1
                    self._last_heartbeat_at = now
                    self._last_heartbeat_error = ""
                    if status:
                        self._last_status = status
                    elif response:
                        self._last_status = {**self._last_status, "last_heartbeat": response}
                self._write_status_snapshot()
            except Exception as exc:
                with self._state_lock:
                    self._last_heartbeat_error = str(exc)
                self._write_status_snapshot()
                LOGGER.warning("STM heartbeat failed: %s", exc)
            self._stop_event.wait(self.heartbeat_interval_s)

    def _write_status_snapshot(self) -> None:
        if not self.device_root:
            return
        try:
            save_stm_status(self.device_root, self.status_snapshot())
        except Exception as exc:
            LOGGER.debug("Failed to write STM status snapshot: %s", exc)

    def _can_status_snapshot(self) -> dict:
        try:
            if self._last_status and isinstance(self._last_status.get("can"), dict):
                return dict(self._last_status["can"])
            if self.context.simulator:
                return self.context.simulator.get_can_status()
        except Exception as exc:
            return {"enabled": False, "last_error": str(exc)}
        return {}


def create_spi_comm_manager(
    *,
    simulation_mode: bool = False,
    can_channel: str = "vcan0",
    timeout_s: float = 1.0,
    heartbeat_interval_s: float = 1.0,
    boot_timeout_s: float = 2.0,
    device_root: Optional[Path] = None,
    traffic_monitor_enabled: bool = True,
    traffic_log_lines: int = 1000,
    traffic_log_files: int = 10,
    traffic_log_max_bytes: int = 1024 * 1024,
    traffic_clear_on_start: bool = True,
    bus_settings: Optional[Dict[str, Dict[str, object]]] = None,
    telemetry_enabled: bool = True,
    telemetry_interval_s: float = 0.1,
    telemetry_channels: Optional[Iterable[Mapping[str, object]]] = None,
    telemetry_batch_size: int = 128,
    can_config: Optional[dict] = None,
) -> SpiCommManager:
    traffic_recorder = None
    if traffic_monitor_enabled:
        log_dir = device_root / "state" / "system_logs" if device_root else None
        traffic_recorder = SpiTrafficRecorder(
            log_dir=log_dir,
            max_lines=traffic_log_lines,
            max_files=traffic_log_files,
            max_bytes=traffic_log_max_bytes,
            clear_on_start=traffic_clear_on_start,
            bus_settings=bus_settings,
        )
    can_recorder = None
    can_config = dict(can_config or {})
    if bool(can_config.get("log_enabled", True)) and device_root is not None:
        can_recorder = CanTrafficRecorder(
            log_dir=device_root / "state" / "system_logs",
            max_lines=traffic_log_lines,
            max_files=int(can_config.get("log_max_files", 5)),
            max_bytes=int(can_config.get("log_max_file_size", traffic_log_max_bytes)),
            clear_on_start=traffic_clear_on_start,
        )
    context = create_spi_comm_context(
        simulation_mode=simulation_mode,
        can_channel=can_channel,
        timeout_s=timeout_s,
        traffic_recorder=traffic_recorder,
        can_config=can_config,
        can_traffic_recorder=can_recorder,
    )
    telemetry_bridge = None
    telemetry_config = None
    if telemetry_enabled and device_root is not None:
        channels = list(
            telemetry_channels
            or [
                {"channel": "adc0", "parameter": "pBrakeFront", "scale": 50.0, "offset": 0.0, "rate_hz": 50.0},
                {"channel": "adc1", "parameter": "pBrakeRear", "scale": 20.0, "offset": 0.0, "rate_hz": 50.0},
            ]
        )
        telemetry_config = {
            "entries": [
                {
                    "channel": str(entry.get("channel", "")),
                    "parameter": str(entry.get("parameter", "")),
                    "scale": float(entry.get("scale", 1.0)),
                    "offset": float(entry.get("offset", 0.0)),
                    "rate_hz": float(entry.get("rate_hz", 50.0)),
                }
                for entry in channels
                if entry.get("channel") and entry.get("parameter")
            ]
        }
        telemetry_bridge = StmTelemetryBridge(
            data_client=context.data,
            device_root=device_root,
            interval_s=telemetry_interval_s,
            batch_size=telemetry_batch_size,
        )
    return SpiCommManager(
        context=context,
        simulation_mode=simulation_mode,
        heartbeat_interval_s=heartbeat_interval_s,
        boot_timeout_s=boot_timeout_s,
        device_root=device_root,
        telemetry_bridge=telemetry_bridge,
        telemetry_config=telemetry_config,
        can_config=can_config,
    )
