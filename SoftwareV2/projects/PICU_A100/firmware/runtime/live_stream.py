from __future__ import annotations

import argparse
import json
import socketserver
import sys
import threading
import time
import random
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional


def _detect_repo_root(script_path: Path) -> Path:
    for parent in script_path.parents:
        if (parent / "sysadmin").is_dir():
            return parent
    return script_path.parents[2]


SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = _detect_repo_root(SCRIPT_PATH)
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

import simple_toml  # type: ignore
from config_loader import load_project_config  # type: ignore

PROJECT_ROOT = SCRIPT_PATH.parents[2]
PROJECT_CONFIG = load_project_config(PROJECT_ROOT)
PROJECT_NETWORK = PROJECT_CONFIG["network"]
SESSION_TIMEOUT = float(PROJECT_NETWORK.get("session_timeout_s", 10.0))

from connection_state import load_connections, validate_session  # type: ignore
from logger_core import load_parameters
from logger_core.metrics import (
    configure_can_state_file,
    configure_synthetic_signals,
    configure_telemetry_state_file,
    get_can_parameter_state,
    resolve_metrics_provider,
    resolve_param_value,
)


class LiveStreamContext:
    def __init__(
        self,
        device_root: Path,
        *,
        metrics_source: str = "auto",
        metrics_module: str = "modules.windows_system",
        session_timeout: float = SESSION_TIMEOUT,
        max_fps: float = 20.0,
        stats=None,
    ):
        self.device_root = device_root
        self.artefact_dir = device_root / "artefacts" / "active"
        self.parameters = self._load_parameters()
        self.metrics_sampler = resolve_metrics_provider(metrics_source, metrics_module)
        configure_synthetic_signals(self.artefact_dir / "synthetic_signals.toml")
        configure_telemetry_state_file(device_root / "state" / "stm_telemetry.json")
        configure_can_state_file(device_root / "state" / "stm_can_parameters.json")
        self.shutdown_event = threading.Event()
        self.stats = stats
        self.session_timeout = session_timeout
        self.max_fps = max(0.0, float(max_fps))
        self.start_time = time.monotonic()
        self.metrics_cache: Dict = {}
        self.metrics_ts = 0.0
        self.metrics_interval = 0.1
        self.metrics_lock = threading.Lock()

    def _load_parameters(self) -> Dict[str, dict]:
        path = self.artefact_dir / "parameters.toml"
        if not path.exists():
            return {}
        params = load_parameters(path)
        return {entry["name"]: entry for entry in params}

    def get_layout_entries(self, slot_id: int) -> List[dict]:
        connections = load_connections(self.device_root)
        info = connections.get(slot_id)
        if not info:
            return []
        layout_path = info.get("layout_path")
        if not layout_path:
            return []
        path = Path(layout_path)
        if not path.exists():
            return []
        try:
            data = simple_toml.load(path)
        except Exception:
            return []
        return data.get("entries", [])

    def sample_metrics(self) -> Dict:
        if not self.metrics_sampler:
            return {}
        return self.metrics_sampler.sample()

    def get_metrics(self, now: Optional[float] = None) -> Dict:
        if not self.metrics_sampler:
            return {}
        timestamp = now if now is not None else time.monotonic()
        with self.metrics_lock:
            if (timestamp - self.metrics_ts) >= self.metrics_interval:
                self.metrics_cache = self.metrics_sampler.sample()
                self.metrics_ts = timestamp
            return dict(self.metrics_cache)

    def sample_index(self, rate_hz: float, now: Optional[float] = None) -> int:
        if rate_hz <= 0:
            return 0
        timestamp = now if now is not None else time.monotonic()
        elapsed = max(0.0, timestamp - self.start_time)
        return int(elapsed * rate_hz)

    def noise_rng(self, name: str, sample_index: int) -> random.Random:
        seed_src = f"{name}:{sample_index}".encode("utf-8")
        seed = zlib.crc32(seed_src) & 0xFFFFFFFF
        return random.Random(seed)

    def stop(self) -> None:
        self.shutdown_event.set()


class LiveStreamSession:
    def __init__(self, context: LiveStreamContext, slot_id: int, entries: List[dict]):
        self.context = context
        self.slot_id = slot_id
        self.entries = self._prepare_entries(entries)
        self.min_frame_interval = 1.0 / context.max_fps if context.max_fps > 0 else 0.0

    def _prepare_entries(self, entries: List[dict]) -> List[dict]:
        prepared: List[dict] = []
        now = time.monotonic()
        for entry in entries:
            param_name = entry.get("parameter")
            if not param_name:
                continue
            definition = self.context.parameters.get(param_name)
            if not definition:
                continue
            rate = float(entry.get("rate_hz", 5.0) or 5.0)
            if rate <= 0:
                rate = 1.0
            interval = 1.0 / rate
            prepared.append(
                {
                    "name": param_name,
                    "label": entry.get("label", param_name),
                    "unit": entry.get("unit", ""),
                    "rate_hz": rate,
                    "interval": interval,
                    "next_due": now,
                    "definition": definition,
                }
            )
        return prepared

    def stream(self, writer) -> None:
        if not self.entries:
            writer.write(json.dumps({"status": "error", "message": "no parameters in live layout"}).encode("utf-8") + b"\n")
            writer.flush()
            return
        try:
            writer.write(
                json.dumps({"status": "ok", "message": "subscribed", "slot": self.slot_id, "count": len(self.entries)}).encode("utf-8")
                + b"\n"
            )
            writer.flush()
        except Exception:
            return
        last_emit = 0.0
        while not self.context.shutdown_event.is_set():
            now = time.monotonic()
            if self.min_frame_interval > 0 and (now - last_emit) < self.min_frame_interval:
                remaining = self.min_frame_interval - (now - last_emit)
                time.sleep(max(0.001, min(remaining, 0.02)))
                continue
            due = [entry for entry in self.entries if now >= entry["next_due"]]
            if not due:
                next_due = min((entry["next_due"] for entry in self.entries), default=now + 0.05)
                sleep_s = max(0.001, min(next_due - now, 0.02))
                time.sleep(sleep_s)
                continue
            metrics = self.context.get_metrics(now)
            timestamp = datetime.now(timezone.utc).isoformat()
            values: List[dict] = []
            for entry in due:
                sample_idx = self.context.sample_index(entry["rate_hz"], now)
                param_def = entry["definition"]
                try:
                    if str(param_def.get("producer_source", "")).lower() == "stm32_can":
                        can_state = get_can_parameter_state(entry["name"]) or {}
                        value = float(can_state.get("value", param_def.get("default", 0.0)))
                        source = str(can_state.get("source", "stm32_can"))
                        valid = bool(can_state.get("valid", False))
                        age_ms = can_state.get("age_ms")
                    else:
                        rng = self.context.noise_rng(entry["name"], sample_idx)
                        value = resolve_param_value(
                            param_def,
                            {"sample_index": sample_idx},
                            metrics,
                            sample_idx,
                            rng=rng,
                        )
                        source = str(param_def.get("producer_source", "unknown"))
                        valid = True
                        age_ms = None
                except Exception:
                    value = 0.0
                    source = str(param_def.get("producer_source", "unknown"))
                    valid = False
                    age_ms = None
                next_due = entry["next_due"] + entry["interval"]
                while next_due <= now:
                    next_due += entry["interval"]
                entry["next_due"] = next_due
                values.append(
                    {
                        "parameter": entry["name"],
                        "value": value,
                        "unit": entry["unit"],
                        "label": entry["label"],
                        "rate_hz": entry["rate_hz"],
                        "source": source,
                        "valid": valid,
                        "age_ms": age_ms,
                    }
                )
            payload = {"slot": self.slot_id, "timestamp": timestamp, "values": values}
            try:
                payload_bytes = json.dumps(payload).encode("utf-8")
                writer.write(payload_bytes + b"\n")
                writer.flush()
                if self.context.stats:
                    self.context.stats.record_send(len(payload_bytes) + 1, len(values), timestamp)
                last_emit = now
            except BrokenPipeError:
                break
            except Exception:
                if self.context.stats:
                    self.context.stats.record_error("send failed")
                break


class LiveStreamTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass, context: LiveStreamContext):
        super().__init__(server_address, RequestHandlerClass)
        self.context = context


class LiveStreamRequestHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        context: LiveStreamContext = self.server.context  # type: ignore[attr-defined]
        connected = False
        try:
            header = self.rfile.readline()
            if not header:
                return
            request = json.loads(header.decode("utf-8"))
            slot = request.get("slot")
            token = request.get("session_token")
            if slot is None or not token:
                self._send_error("slot and session_token required")
                return
            slot_id = int(slot)
            validate_session(context.device_root, slot_id, str(token), timeout_seconds=context.session_timeout)
            entries = context.get_layout_entries(slot_id)
            if context.stats:
                context.stats.client_connected()
                connected = True
            session = LiveStreamSession(context, slot_id, entries)
            session.stream(self.wfile)
        except json.JSONDecodeError:
            self._send_error("invalid handshake payload")
        except Exception as exc:
            self._send_error(str(exc))
        finally:
            if connected and context.stats:
                context.stats.client_disconnected()

    def _send_error(self, message: str) -> None:
        try:
            self.wfile.write(json.dumps({"status": "error", "message": message}).encode("utf-8") + b"\n")
            self.wfile.flush()
        except Exception:
            pass


class LiveStreamServer(threading.Thread):
    def __init__(
        self,
        device_root: Path,
        *,
        host: str,
        port: int,
        metrics_source: str = "auto",
        metrics_module: str = "modules.windows_system",
        max_fps: float = 20.0,
        stats_path: Optional[Path] = None,
        stats_interval: float = 1.0,
    ):
        super().__init__(daemon=True)
        stats = None
        if stats_path:
            stats = StreamStats(stats_path, stats_interval, host=host, port=port, device_root=device_root)
        self.context = LiveStreamContext(
            device_root,
            metrics_source=metrics_source,
            metrics_module=metrics_module,
            max_fps=max_fps,
            stats=stats,
        )
        self.server = LiveStreamTCPServer((host, port), LiveStreamRequestHandler, self.context)
        self._stats_thread = None

    def run(self) -> None:
        if self.context.stats:
            self._stats_thread = StatsWriter(self.context.stats, self.context.shutdown_event)
            self._stats_thread.start()
        try:
            self.server.serve_forever()
        except Exception:
            pass

    def stop(self) -> None:
        self.context.stop()
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass
        if self.context.stats:
            self.context.stats.write(force=True)


class StreamStats:
    def __init__(self, path: Path, interval: float, *, host: str, port: int, device_root: Path):
        self.path = path if path.is_absolute() else Path.cwd() / path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.interval = max(0.5, interval)
        self.lock = threading.Lock()
        self.last_write = 0.0
        now = datetime.now(timezone.utc).isoformat()
        self.data = {
            "host": host,
            "port": port,
            "device_root": str(device_root),
            "frames_sent": 0,
            "values_sent": 0,
            "bytes_sent": 0,
            "send_errors": 0,
            "active_clients": 0,
            "last_frame_ts": "",
            "last_error": "",
            "updated": now,
        }

    def record_send(self, bytes_sent: int, values: int, timestamp: str) -> None:
        with self.lock:
            self.data["frames_sent"] += 1
            self.data["values_sent"] += int(values)
            self.data["bytes_sent"] += int(bytes_sent)
            self.data["last_frame_ts"] = timestamp
            self.data["updated"] = datetime.now(timezone.utc).isoformat()

    def record_error(self, message: str) -> None:
        with self.lock:
            self.data["send_errors"] += 1
            self.data["last_error"] = message
            self.data["updated"] = datetime.now(timezone.utc).isoformat()

    def client_connected(self) -> None:
        with self.lock:
            self.data["active_clients"] += 1
            self.data["updated"] = datetime.now(timezone.utc).isoformat()

    def client_disconnected(self) -> None:
        with self.lock:
            self.data["active_clients"] = max(0, int(self.data["active_clients"]) - 1)
            self.data["updated"] = datetime.now(timezone.utc).isoformat()

    def write(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and (now - self.last_write) < self.interval:
            return
        with self.lock:
            payload = dict(self.data)
            payload["updated"] = datetime.now(timezone.utc).isoformat()
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self.last_write = now


class StatsWriter(threading.Thread):
    def __init__(self, stats: StreamStats, shutdown_event: threading.Event):
        super().__init__(daemon=True)
        self.stats = stats
        self.shutdown_event = shutdown_event

    def run(self) -> None:
        while not self.shutdown_event.is_set():
            self.stats.write()
            self.shutdown_event.wait(0.5)


def main() -> None:
    parser = argparse.ArgumentParser(description="Live JSON-line stream server for dashboard telemetry.")
    parser.add_argument("--device-root", type=Path, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9041)
    parser.add_argument("--metrics-source", default="auto")
    parser.add_argument("--metrics-module", default="modules.windows_system")
    parser.add_argument("--max-fps", type=float, default=float(PROJECT_NETWORK.get("live_max_fps", 20.0)))
    parser.add_argument("--stats-path", type=Path)
    parser.add_argument("--stats-interval", type=float, default=1.0)
    args = parser.parse_args()

    device_root = args.device_root if args.device_root.is_absolute() else Path.cwd() / args.device_root
    stats_path = args.stats_path
    if stats_path and not stats_path.is_absolute():
        stats_path = Path.cwd() / stats_path
    server = LiveStreamServer(
        device_root,
        host=args.host,
        port=args.port,
        metrics_source=args.metrics_source,
        metrics_module=args.metrics_module,
        max_fps=args.max_fps,
        stats_path=stats_path,
        stats_interval=args.stats_interval,
    )
    server.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()


if __name__ == "__main__":
    main()
