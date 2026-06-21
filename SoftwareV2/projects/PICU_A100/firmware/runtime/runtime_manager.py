from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Optional

from logger_core import (
    LogSessionWriter,
    build_gain_offset_map,
    configure_can_state_file,
    load_config,
    load_log_layout,
    load_parameters,
    prepare_schedule,
    resolve_metrics_provider,
    select_log_parameters,
    update_laplist,
)
from logger_core.metrics import configure_synthetic_signals, configure_telemetry_state_file, register_param_override
from runtime_state import load_runtime_state, update_runtime_state


class RuntimeManager:
    """Background worker that continuously produces logs while logging is enabled."""

    CHUNK_CYCLES = 200

    def __init__(
        self,
        device_root: Path,
        *,
        metrics_source: str = "auto",
        metrics_module: str = "modules.windows_system",
    ):
        self.device_root = device_root
        self.artefact_dir = device_root / "artefacts" / "active"
        self.logs_dir = device_root / "logs"
        self.counter_path = device_root / "state" / "log_counter.txt"
        self.laplist_path = self.logs_dir / "laplist.toml"
        configure_synthetic_signals(self.artefact_dir / "synthetic_signals.toml")
        configure_telemetry_state_file(device_root / "state" / "stm_telemetry.json")
        configure_can_state_file(device_root / "state" / "stm_can_parameters.json")
        self.metrics_sampler = resolve_metrics_provider(metrics_source, metrics_module)
        self.log_event = threading.Event()
        self.shutdown_event = threading.Event()
        self.state_lock = threading.Lock()
        self.thread = threading.Thread(target=self._run_loop, name="runtime_logger", daemon=True)
        self.logging_enabled = False
        self._resume_after_download = False
        self.current_state = "idle"
        self.last_logfile = ""
        self.log_session: Optional[LogSessionWriter] = None
        register_param_override("bLogManual", self._manual_override_value)
        register_param_override("logState", self._log_state_value)

    def start(self) -> None:
        if self.thread.is_alive():
            return
        self.thread.start()
        self._update_state("idle")

    def shutdown(self) -> None:
        if not self.thread.is_alive():
            return
        self.shutdown_event.set()
        self.log_event.set()
        self.thread.join(timeout=5)
        self._finalize_log_session()

    def start_logging(self) -> None:
        if not self.thread.is_alive():
            self.start()
        state = load_runtime_state(self.device_root)
        if state.get("boot_mode_active"):
            raise RuntimeError("runtime is in boot mode; logging cannot start")
        with self.state_lock:
            self.logging_enabled = True
            self._resume_after_download = False
        self.log_event.set()
        self._update_state("logging")

    def stop_logging(self) -> None:
        with self.state_lock:
            self.logging_enabled = False
            self._resume_after_download = False
        self.log_event.clear()
        self._finalize_log_session()
        self._update_state("idle")

    def pause_for_download(self) -> bool:
        with self.state_lock:
            was_logging = self.logging_enabled
            self._resume_after_download = was_logging
            self.logging_enabled = False
        self.log_event.clear()
        self._finalize_log_session()
        self._update_state("downloading")
        return was_logging

    def resume_post_download(self) -> bool:
        with self.state_lock:
            should_resume = self._resume_after_download
            self._resume_after_download = False
        if should_resume:
            self.start_logging()
        else:
            self._update_state("idle")
        return should_resume

    def clear_logs(self) -> None:
        self.stop_logging()
        if self.logs_dir.exists():
            for path in self.logs_dir.glob("*"):
                if path.is_dir():
                    continue
                path.unlink(missing_ok=True)  # type: ignore[arg-type]
        self.laplist_path.unlink(missing_ok=True)  # type: ignore[arg-type]
        self.last_logfile = ""
        self._update_state("idle")

    def _run_loop(self) -> None:
        update_runtime_state(self.device_root, log_state="idle", logging_enabled=False)
        while not self.shutdown_event.is_set():
            if not self.log_event.is_set():
                self._update_state("idle")
                self.log_event.wait(timeout=0.5)
                continue
            try:
                self._perform_logging_chunk()
            except Exception as exc:  # pragma: no cover
                print(f"[runtime] logging chunk failed: {exc}")
                time.sleep(1.0)

    def _perform_logging_chunk(self) -> None:
        if not self._ensure_log_session():
            time.sleep(1.0)
            return
        if self.log_session is None:
            time.sleep(0.5)
            return
        self.log_session.append_chunk(self.CHUNK_CYCLES)
        self._update_state("logging")

    def _prepare_schedule(self) -> Optional[tuple[list[dict], int, dict]]:
        parameters_path = self.artefact_dir / "parameters.toml"
        log_layout_path = self.artefact_dir / "log_layout.toml"
        config_path = self.artefact_dir / "config.toml"
        if not parameters_path.exists() or not log_layout_path.exists():
            return None
        params = load_parameters(parameters_path)
        if not params:
            return None
        layout = load_log_layout(log_layout_path)
        selected = select_log_parameters(params, layout)
        if not selected:
            return None
        base_rate_hz = prepare_schedule(selected)
        config = load_config(config_path) if config_path.exists() else {}
        gain_offsets = build_gain_offset_map(config)
        return selected, base_rate_hz, gain_offsets

    def _ensure_log_session(self) -> bool:
        if self.log_session is not None:
            return True
        prepared = self._prepare_schedule()
        if prepared is None:
            return False
        selected, base_rate_hz, gain_offsets = prepared
        try:
            self.log_session = LogSessionWriter(
                selected,
                base_rate_hz,
                self.logs_dir,
                self.counter_path,
                gain_offsets,
                self.metrics_sampler,
            )
        except Exception as exc:  # pragma: no cover
            print(f"[runtime] failed to start log session: {exc}")
            self.log_session = None
            return False
        return True

    def _finalize_log_session(self) -> None:
        if not self.log_session:
            return
        logfile, entry_count, log_counter = self.log_session.finalize()
        self.log_session = None
        if entry_count > 0:
            update_laplist(logfile, self.laplist_path, log_counter)
            self.last_logfile = logfile.as_posix()
        else:
            logfile.unlink(missing_ok=True)  # type: ignore[arg-type]

    def _manual_override_value(self) -> float:
        with self.state_lock:
            return 1.0 if self.logging_enabled else 0.0

    def _log_state_value(self) -> float:
        mapping = {"idle": 0.0, "logging": 1.0, "downloading": 2.0, "boot": 3.0}
        with self.state_lock:
            return mapping.get(self.current_state, 0.0)

    def _update_state(self, state: str) -> None:
        with self.state_lock:
            self.current_state = state
            logging_flag = self.logging_enabled and state == "logging"
            resume_flag = self._resume_after_download
            last_log = self.last_logfile
        update_runtime_state(
            self.device_root,
            log_state=state,
            logging_enabled=logging_flag,
            last_logfile=last_log,
            resume_pending=resume_flag,
        )
