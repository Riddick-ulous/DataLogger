#!/usr/bin/env python3
import argparse
import json
import socketserver
import threading
import sys
from pathlib import Path, PurePosixPath
from typing import List, Optional
from datetime import datetime, timezone

try:  # pragma: no cover - prefer package import when available
    from .bootloader import Bootloader
except ImportError:  # pragma: no cover - fallback when run as script
    from bootloader import Bootloader
from device_state import load_network_info, update_network_info
from runtime_state import load_runtime_state, update_runtime_state
from connection_state import expire_sessions, merged_slots, reserve_slot, release_slot, validate_session, update_slot_layout
from spi_comm.status_store import load_stm_status
from spi_comm.can_types import CanFrame
from discovery_sender import send_discovery_once

SCRIPT_PATH = Path(__file__).resolve()
PROJECT_ROOT = SCRIPT_PATH.parents[2]
REPO_ROOT = SCRIPT_PATH.parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from config_loader import load_project_config  # type: ignore
from sysadmin.scripts.log_utils import append_log_line  # type: ignore

PROJECT_CONFIG = load_project_config(PROJECT_ROOT)
PROJECT_NETWORK = PROJECT_CONFIG["network"]
SESSION_TIMEOUT = float(PROJECT_NETWORK.get("session_timeout_s", 10.0))
SESSION_INTERVAL = float(PROJECT_NETWORK.get("session_check_interval_s", 1.0))
DEFAULT_DEVICE_ROOT = Path(PROJECT_CONFIG["project"]["device_root"])


def compute_sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_response(handler, status: str, message: str, extra: Optional[dict] = None) -> None:
    payload = {"status": status, "message": message}
    if extra:
        payload.update(extra)
    handler.wfile.write(json.dumps(payload).encode("utf-8") + b"\n")


def normalize_remote_filename(filename: str) -> tuple[Path, str]:
    raw_name = str(filename or "").replace("\\", "/").strip()
    remote = PurePosixPath(raw_name)
    parts = remote.parts
    if not raw_name or remote.is_absolute() or not parts:
        raise ValueError("unsafe filename")
    if any(part in {"", ".", ".."} or ":" in part for part in parts):
        raise ValueError("unsafe filename")
    return Path(*parts), "/".join(parts)


def inbox_temp_path(inbox_dir: Path, remote_path: Path) -> Path:
    return inbox_dir / ("incoming_" + "__".join(remote_path.parts))


class SessionMonitor(threading.Thread):
    def __init__(self, device_root: Path, timeout: float = 10.0, interval: float = 1.0):
        super().__init__(daemon=True)
        self.device_root = device_root
        self.timeout = timeout
        self.interval = interval
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        while not self._stop_event.is_set():
            expire_sessions(self.device_root, self.timeout)
            self._stop_event.wait(self.interval)


class DeviceContext:
    def __init__(
        self,
        device_root: Path,
        runtime_manager=None,
        power_controller=None,
        spi_comm_manager=None,
        *,
        discovery_address: Optional[str] = None,
        discovery_port: Optional[int] = None,
        session_timeout: float = SESSION_TIMEOUT,
        session_interval: float = SESSION_INTERVAL,
    ):
        self.device_root = device_root
        self.bootloader = Bootloader(device_root)
        self.runtime_manager = runtime_manager
        self.power_controller = power_controller
        self.spi_comm_manager = spi_comm_manager
        self.system_log_dir = device_root / "state" / "system_logs"
        self.system_log_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.system_log_dir / "network_receiver.log"
        self.control_log_path = self.system_log_dir / "control.log"
        self.inbox_dir = device_root / "network_inbox"
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self.live_layout_dir = device_root / "state" / "live_layouts"
        self.server = None
        self.discovery_address = discovery_address
        self.discovery_port = discovery_port
        self.session_timeout = session_timeout
        self.session_interval = session_interval
        self.session_monitor: Optional[SessionMonitor] = None
        expire_sessions(self.device_root, timeout_seconds=0.0)

    def log(self, message: str) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fp:
            fp.write(message + "\n")

    def resolve_destination(self, target: str) -> Path:
        base = target.lower()
        if base in {"artefact", "artefacts"}:
            return self.device_root / "artefacts" / "active"
        if base in {"config"}:
            return self.device_root / "artefacts" / "active"
        if base in {"logs", "log"}:
            return self.device_root / "logs"
        if base in {"state"}:
            return self.device_root / "state"
        if base in {"runtime", "boot"}:
            return self.device_root / "runtime"
        return self.inbox_dir

    def set_receiver_status(self, status: str, host: Optional[str] = None, port: Optional[int] = None) -> None:
        updates = {"receiver_status": status}
        if host:
            updates["host_ip"] = host
        if port:
            updates["port"] = port
        update_network_info(self.device_root, **updates)

    def attach_runtime_manager(self, runtime_manager) -> None:
        self.runtime_manager = runtime_manager

    def attach_server(self, server) -> None:
        self.server = server

    def _discovery_endpoint(self) -> Optional[tuple[str, int]]:
        if self.discovery_address and self.discovery_port:
            return self.discovery_address, int(self.discovery_port)
        info = load_network_info(self.device_root)
        address = info.get("discovery_address")
        port = info.get("discovery_port")
        if address and port:
            return str(address), int(port)
        return None

    def _notify_state_change(self) -> None:
        endpoint = self._discovery_endpoint()
        if not endpoint:
            return
        try:
            send_discovery_once(self.device_root, endpoint[0], endpoint[1])
        except Exception:
            pass

    def _sanitize_name(self, value: Optional[str], fallback: str) -> str:
        text = value or fallback
        safe = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in text)
        return safe or fallback

    def _store_live_layout(self, entries: List[dict], slot: Optional[int], layout_id: Optional[str], page_id: Optional[str]) -> Path:
        self.live_layout_dir.mkdir(parents=True, exist_ok=True)
        safe_layout = self._sanitize_name(layout_id, "layout")
        safe_page = self._sanitize_name(page_id, "page")
        slot_label = f"slot{slot}" if slot is not None else "slotX"
        target = self.live_layout_dir / f"{safe_layout}_{safe_page}_{slot_label}.toml"
        lines = []
        for entry in entries:
            lines.append("[[entries]]")
            for key, value in entry.items():
                if isinstance(value, str):
                    escaped = value.replace('"', '\\"')
                    lines.append(f'{key} = "{escaped}"')
                elif isinstance(value, bool):
                    lines.append(f"{key} = {'true' if value else 'false'}")
                else:
                    lines.append(f"{key} = {value}")
            lines.append("")
        target.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
        return target

    def start_session_monitor(self, timeout: Optional[float] = None, interval: Optional[float] = None) -> None:
        if self.session_monitor:
            return
        monitor_timeout = self.session_timeout if timeout is None else timeout
        monitor_interval = self.session_interval if interval is None else interval
        self.session_monitor = SessionMonitor(self.device_root, timeout=monitor_timeout, interval=monitor_interval)
        self.session_monitor.start()

    def stop_session_monitor(self) -> None:
        if self.session_monitor:
            self.session_monitor.stop()
            self.session_monitor.join(timeout=2.0)
            self.session_monitor = None

    def _control_log(self, message: str) -> None:
        self.control_log_path.parent.mkdir(parents=True, exist_ok=True)
        line = f"{datetime.now(timezone.utc).isoformat()} {message}"
        append_log_line(self.control_log_path, line, max_lines=1000, max_files=10)

    def _require_runtime(self):
        if self.runtime_manager is None:
            raise RuntimeError("runtime manager is not available on this device")
        return self.runtime_manager

    def _validate_session(self, header: dict, action: str) -> Optional[dict]:
        if action in {"status", "connect"}:
            return None
        slot = header.get("session_slot")
        token = header.get("session_token")
        if slot is None or not token:
            raise RuntimeError("session credentials required")
        return validate_session(self.device_root, int(slot), str(token), timeout_seconds=self.session_timeout)

    def _optional_status_session(self, payload: dict) -> Optional[dict]:
        slot = payload.get("session_slot")
        token = payload.get("session_token")
        if slot is None or not token:
            return None
        return validate_session(self.device_root, int(slot), str(token), timeout_seconds=self.session_timeout)

    def _require_spi_manager(self):
        if self.spi_comm_manager is None:
            raise RuntimeError("SPI communication manager is not available on this device")
        return self.spi_comm_manager

    def _spi_traffic_events(self, payload: dict) -> dict:
        manager = self._require_spi_manager()
        recorder = getattr(manager.context, "traffic_recorder", None)
        if recorder is None:
            raise RuntimeError("SPI traffic monitor is disabled")
        try:
            limit = int(payload.get("limit", 100))
        except Exception:
            limit = 100
        limit = max(1, min(limit, 500))
        bus_filter = str(payload.get("bus", "ALL") or "ALL").upper()
        error_only = bool(payload.get("error_only", False))
        events = recorder.recent_events(limit=limit)
        if bus_filter not in {"", "ALL"}:
            if bus_filter in {"0", "SPI0", "CONTROL"}:
                bus_filter = "SPI0_CONTROL"
            elif bus_filter in {"1", "SPI1", "DATA"}:
                bus_filter = "SPI1_DATA"
            elif bus_filter in {"2", "SPI2", "SERVICE"}:
                bus_filter = "SPI2_SERVICE"
            events = [event for event in events if str(event.get("bus", "")).upper() == bus_filter]
        if error_only:
            events = [event for event in events if event.get("error") or event.get("direction") == "error"]
        return {"events": events, "traffic": recorder.snapshot(), "stm": manager.status_snapshot()}

    def _spi_traffic_clear(self, payload: dict) -> dict:
        manager = self._require_spi_manager()
        recorder = getattr(manager.context, "traffic_recorder", None)
        if recorder is None:
            raise RuntimeError("SPI traffic monitor is disabled")
        clear_logs = bool(payload.get("clear_logs", True))
        recorder.clear(clear_logs=clear_logs)
        try:
            manager._write_status_snapshot()  # Keep the device state file in sync.
        except Exception:
            pass
        return {"cleared": True, "logs_cleared": clear_logs, "traffic": recorder.snapshot()}

    def _stm_sim_set_adc(self, payload: dict) -> dict:
        manager = self._require_spi_manager()
        values = payload.get("values")
        if not isinstance(values, dict):
            channel = payload.get("channel")
            value = payload.get("value")
            if channel is None or value is None:
                raise RuntimeError("values or channel/value required")
            values = {str(channel): float(value)}
        parsed = {}
        for channel, value in values.items():
            parsed[str(channel)] = float(value)
        adc_values = manager.set_simulated_adc_values(parsed)
        return {
            "adc_values": adc_values,
            "stm": manager.status_snapshot(),
        }

    def _can_status(self, payload: dict) -> dict:
        manager = self._require_spi_manager()
        return {"can": manager.can_status(), "stm": manager.status_snapshot()}

    def _can_apply_routing(self, payload: dict) -> dict:
        manager = self._require_spi_manager()
        result = manager.apply_can_routing()
        return {"result": result, "can": manager.can_status(), "stm": manager.status_snapshot()}

    def _can_routing_status(self, payload: dict) -> dict:
        manager = self._require_spi_manager()
        return {"routing": manager.can_routing_status(), "can": manager.can_status(), "stm": manager.status_snapshot()}

    def _can_traffic_events(self, payload: dict) -> dict:
        manager = self._require_spi_manager()
        can_status = manager.can_status()
        try:
            limit = int(payload.get("limit", 100))
        except Exception:
            limit = 100
        limit = max(1, min(limit, 500))
        events = manager.can_events(limit=limit)
        direction = str(payload.get("direction", "") or "").strip().lower()
        if direction:
            events = [event for event in events if str(event.get("direction", "")).lower() == direction]
        error_only = bool(payload.get("error_only", False))
        if error_only:
            events = [event for event in events if event.get("error") or event.get("status") == "error"]
        return {"events": events, "can": can_status, "can_traffic": manager.context.can_traffic_recorder.snapshot() if manager.context.can_traffic_recorder else {}}

    def _can_traffic_clear(self, payload: dict) -> dict:
        manager = self._require_spi_manager()
        return manager.clear_can_events(clear_logs=bool(payload.get("clear_logs", True)))

    def _can_frame_from_payload(self, payload: dict) -> CanFrame:
        can_id = payload.get("can_id", payload.get("arbitration_id"))
        if can_id is None:
            raise RuntimeError("can_id required")
        if isinstance(can_id, str):
            parsed_can_id = int(can_id, 0)
        else:
            parsed_can_id = int(can_id)
        data_hex = str(payload.get("data_hex", payload.get("data", ""))).replace(" ", "")
        return CanFrame(
            can_id=parsed_can_id,
            data=bytes.fromhex(data_hex) if data_hex else b"",
            extended=bool(payload.get("extended", False)),
            fd_format=bool(payload.get("fd", payload.get("fd_format", False))),
            brs=bool(payload.get("brs", False)),
            esi=bool(payload.get("esi", False)),
        )

    def _can_inject_rx(self, payload: dict) -> dict:
        manager = self._require_spi_manager()
        frame = self._can_frame_from_payload(payload)
        return {"can": manager.inject_can_rx_frame(frame), "frame": frame.to_dict()}

    def _can_send_tx(self, payload: dict) -> dict:
        manager = self._require_spi_manager()
        frame = self._can_frame_from_payload(payload)
        return {"result": manager.send_can_tx_frame(frame), "frame": frame.to_dict(), "can": manager.can_status()}

    def _can_set_signal(self, payload: dict) -> dict:
        manager = self._require_spi_manager()
        network = str(payload.get("network", "can0"))
        message = str(payload.get("message", ""))
        signal = str(payload.get("signal", ""))
        if not message or not signal:
            raise RuntimeError("network/message/signal required")
        if payload.get("value") is None:
            raise RuntimeError("value required")
        result = manager.can_set_signal(network, message, signal, float(payload.get("value")))
        return {"result": result, "can": manager.can_status()}

    def handle_control(self, action: str, payload: dict) -> dict:
        expire_sessions(self.device_root, timeout_seconds=self.session_timeout)
        self._control_log(f"{action} {payload}")
        session_info = self._validate_session(payload, action)
        if action == "status":
            state = load_runtime_state(self.device_root)
            response = {"state": state, "slots": merged_slots(self.device_root), "authenticated": False}
            try:
                status_session = self._optional_status_session(payload)
            except Exception:
                status_session = None
            if status_session is not None:
                response["authenticated"] = True
            if self.spi_comm_manager and status_session is not None:
                try:
                    response["stm"] = self.spi_comm_manager.status_snapshot()
                except Exception:
                    response["stm"] = load_stm_status(self.device_root)
            return response
        if action == "connect":
            slot_id = payload.get("slot")
            key = payload.get("key")
            client_id = payload.get("client_id") or "client"
            if slot_id is None or not key:
                raise RuntimeError("slot and key required for connect")
            session = reserve_slot(self.device_root, int(slot_id), str(client_id), str(key))
            self._notify_state_change()
            return {"session": session, "slots": merged_slots(self.device_root)}
        if action == "disconnect":
            if session_info is None:
                raise RuntimeError("no active session")
            slot = int(payload.get("session_slot"))
            token = payload.get("session_token", "")
            release_slot(self.device_root, slot, token)
            self._notify_state_change()
            return {"slots": merged_slots(self.device_root)}
        if action == "heartbeat":
            # validate_session already refreshed the timestamp, just mirror current state
            return {"slots": merged_slots(self.device_root)}
        if action == "spi_traffic_status":
            manager = self._require_spi_manager()
            return {"stm": manager.status_snapshot()}
        if action == "spi_traffic_events":
            return self._spi_traffic_events(payload)
        if action == "spi_traffic_clear":
            return self._spi_traffic_clear(payload)
        if action == "stm_sim_set_adc":
            return self._stm_sim_set_adc(payload)
        if action == "can_status":
            return self._can_status(payload)
        if action == "can_apply_routing":
            return self._can_apply_routing(payload)
        if action == "can_routing_status":
            return self._can_routing_status(payload)
        if action == "can_traffic_events":
            return self._can_traffic_events(payload)
        if action == "can_traffic_clear":
            return self._can_traffic_clear(payload)
        if action == "can_inject_rx":
            return self._can_inject_rx(payload)
        if action == "can_send_tx":
            return self._can_send_tx(payload)
        if action == "can_set_signal":
            return self._can_set_signal(payload)
        if action == "update_live_layout":
            if session_info is None:
                raise RuntimeError("session credentials required")
            entries = payload.get("entries")
            if not isinstance(entries, list) or not entries:
                raise RuntimeError("entries payload missing")
            layout_id = payload.get("layout_id")
            page_id = payload.get("page_id")
            slot = payload.get("session_slot")
            target = self._store_live_layout(entries, slot, layout_id, page_id)
            if slot is not None:
                try:
                    update_slot_layout(
                        self.device_root,
                        int(slot),
                        layout_path=str(target),
                        layout_id=str(layout_id or ""),
                        layout_page=str(page_id or ""),
                    )
                except Exception:
                    pass
            self._notify_state_change()
            return {
                "path": target.as_posix(),
                "entries_count": len(entries),
                "layout_id": layout_id,
                "page_id": page_id,
            }
        if action == "start_logging":
            manager = self._require_runtime()
            manager.start_logging()
            self._notify_state_change()
            return {"state": load_runtime_state(self.device_root)}
        if action == "stop_logging":
            manager = self._require_runtime()
            manager.stop_logging()
            self._notify_state_change()
            return {"state": load_runtime_state(self.device_root)}
        if action == "pause_for_download":
            manager = self._require_runtime()
            was_logging = manager.pause_for_download()
            self._notify_state_change()
            return {"resumed": was_logging, "state": load_runtime_state(self.device_root)}
        if action == "resume_after_download":
            manager = self._require_runtime()
            resumed = manager.resume_post_download()
            self._notify_state_change()
            return {"resumed": resumed, "state": load_runtime_state(self.device_root)}
        if action == "clear_logs":
            manager = self._require_runtime()
            manager.clear_logs()
            self._notify_state_change()
            return {"state": load_runtime_state(self.device_root)}
        if action == "enter_boot_mode":
            update_runtime_state(self.device_root, boot_mode_request=True)
            self._notify_state_change()
            return {"state": load_runtime_state(self.device_root)}
        if action == "start_runtime":
            manager = self._require_runtime()
            manager.start()
            state = update_runtime_state(
                self.device_root,
                boot_mode_active=False,
                boot_mode_request=False,
            )
            self._notify_state_change()
            return {"state": state}
        if action == "power_off":
            if self.power_controller:
                self.power_controller.request_shutdown()
            return {"state": load_runtime_state(self.device_root)}
        if action == "reboot":
            if self.power_controller:
                self.power_controller.request_reboot()
            return {"state": load_runtime_state(self.device_root)}
        raise RuntimeError(f"unknown control action {action}")


class TransferRequestHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        context: DeviceContext = self.server.context  # type: ignore[attr-defined]
        while True:
            header_line = self.rfile.readline()
            if not header_line:
                break
            header_line = header_line.strip()
            if not header_line:
                continue
            try:
                header = json.loads(header_line.decode("utf-8"))
            except json.JSONDecodeError as exc:
                write_response(self, "error", f"invalid header: {exc}")
                return
            command = header.get("command")
            if command == "control":
                action = header.get("action")
                if not action:
                    write_response(self, "error", "missing control action")
                    return
                try:
                    result = context.handle_control(action, header)
                except Exception as exc:
                    write_response(self, "error", str(exc))
                else:
                    write_response(self, "ok", f"{action} handled", result)
                return
            if command != "put":
                write_response(self, "error", f"unsupported command {command}")
                return
            filename = header.get("filename")
            size = int(header.get("size", 0))
            sha256 = header.get("sha256", "")
            target = header.get("target", "artefact")
            if not filename or size <= 0 or not sha256:
                write_response(self, "error", "missing filename/size/sha256")
                return
            try:
                remote_path, remote_display = normalize_remote_filename(str(filename))
            except ValueError as exc:
                write_response(self, "error", str(exc))
                return
            session_slot = header.get("session_slot")
            session_token = header.get("session_token")
            if session_slot is None or not session_token:
                write_response(self, "error", "session credentials missing")
                return
            expire_sessions(context.device_root, timeout_seconds=context.session_timeout)
            try:
                validate_session(context.device_root, int(session_slot), str(session_token), timeout_seconds=context.session_timeout)
            except Exception as exc:
                write_response(self, "error", f"session rejected: {exc}")
                return
            temp_path = inbox_temp_path(context.inbox_dir, remote_path)
            temp_path.parent.mkdir(parents=True, exist_ok=True)
            with temp_path.open("wb") as fp:
                remaining = size
                while remaining > 0:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        write_response(self, "error", "connection closed during transfer")
                        temp_path.unlink(missing_ok=True)  # type: ignore[attr-defined]
                        return
                    fp.write(chunk)
                    remaining -= len(chunk)
            actual_hash = compute_sha256(temp_path)
            if actual_hash.lower() != sha256.lower():
                temp_path.unlink(missing_ok=True)  # type: ignore[attr-defined]
                write_response(self, "error", f"hash mismatch (got {actual_hash})")
                return
            if target in {"runtime", "boot"}:
                runtime_state = load_runtime_state(context.device_root)
                if not runtime_state.get("boot_mode_active"):
                    temp_path.unlink(missing_ok=True)  # type: ignore[attr-defined]
                    write_response(self, "error", "runtime update requires boot mode")
                    return
                try:
                    staged = context.bootloader.stage_package(temp_path, sha256, remote_display)
                    context.bootloader.apply_runtime_package(staged)
                    write_response(self, "ok", f"runtime updated from {remote_display}")
                except Exception as exc:  # pragma: no cover
                    write_response(self, "error", f"bootloader failed: {exc}")
                finally:
                    temp_path.unlink(missing_ok=True)  # type: ignore[attr-defined]
            else:
                destination_dir = context.resolve_destination(target)
                destination_dir.mkdir(parents=True, exist_ok=True)
                dest_path = destination_dir / remote_path
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                temp_path.replace(dest_path)
                context.log(f"Stored {remote_display} -> {dest_path} ({target})")
                write_response(self, "ok", f"stored {remote_display}", {"path": dest_path.as_posix()})


class DeviceServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass, context: DeviceContext):
        super().__init__(server_address, RequestHandlerClass)
        self.context = context


def main() -> None:
    parser = argparse.ArgumentParser(description="Device network receiver prototype")
    parser.add_argument("--device-root", type=Path, default=DEFAULT_DEVICE_ROOT)
    parser.add_argument("--host", default=PROJECT_NETWORK["default_host"])
    parser.add_argument("--port", type=int, default=int(PROJECT_NETWORK["control_port"]))
    args = parser.parse_args()
    device_root = args.device_root if args.device_root.is_absolute() else Path.cwd() / args.device_root
    context = DeviceContext(device_root)
    context.set_receiver_status("online", host=args.host, port=args.port)
    context.start_session_monitor()
    with DeviceServer((args.host, args.port), TransferRequestHandler, context) as server:
        print(f"[receiver] listening on {args.host}:{args.port} for device-root {device_root}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("[receiver] shutting down")
        finally:
            context.stop_session_monitor()
            context.set_receiver_status("offline")


if __name__ == "__main__":
    main()
