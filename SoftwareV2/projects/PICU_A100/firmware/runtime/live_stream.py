from __future__ import annotations

import json
import socketserver
import sys
import threading
import time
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
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

import simple_toml  # type: ignore
from config_loader import load_project_config  # type: ignore

from connection_state import load_connections, validate_session  # type: ignore
from logger_core import load_parameters
from logger_core.metrics import (
    configure_synthetic_signals,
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
    ):
        self.device_root = device_root
        self.artefact_dir = device_root / "artefacts" / "active"
        self.parameters = self._load_parameters()
        self.metrics_sampler = resolve_metrics_provider(metrics_source, metrics_module)
        configure_synthetic_signals(self.artefact_dir / "synthetic_signals.toml")
        self.shutdown_event = threading.Event()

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

    def stop(self) -> None:
        self.shutdown_event.set()


class LiveStreamSession:
    def __init__(self, context: LiveStreamContext, slot_id: int, entries: List[dict]):
        self.context = context
        self.slot_id = slot_id
        self.entries = self._prepare_entries(entries)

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
                    "sample_index": 0,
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
        while not self.context.shutdown_event.is_set():
            now = time.monotonic()
            due = [entry for entry in self.entries if now >= entry["next_due"]]
            if not due:
                time.sleep(0.05)
                continue
            metrics = self.context.sample_metrics()
            timestamp = datetime.now(timezone.utc).isoformat()
            values: List[dict] = []
            for entry in due:
                sample_idx = entry["sample_index"]
                param_def = entry["definition"]
                try:
                    value = resolve_param_value(param_def, {"sample_index": sample_idx}, metrics, sample_idx)
                except Exception:
                    value = 0.0
                entry["sample_index"] = sample_idx + 1
                entry["next_due"] += entry["interval"]
                values.append(
                    {
                        "parameter": entry["name"],
                        "value": value,
                        "unit": entry["unit"],
                        "label": entry["label"],
                        "rate_hz": entry["rate_hz"],
                    }
                )
            payload = {"slot": self.slot_id, "timestamp": timestamp, "values": values}
            try:
                writer.write(json.dumps(payload).encode("utf-8") + b"\n")
                writer.flush()
            except BrokenPipeError:
                break
            except Exception:
                break


class LiveStreamTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass, context: LiveStreamContext):
        super().__init__(server_address, RequestHandlerClass)
        self.context = context


class LiveStreamRequestHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        context: LiveStreamContext = self.server.context  # type: ignore[attr-defined]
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
            validate_session(context.device_root, slot_id, str(token))
            entries = context.get_layout_entries(slot_id)
            session = LiveStreamSession(context, slot_id, entries)
            session.stream(self.wfile)
        except json.JSONDecodeError:
            self._send_error("invalid handshake payload")
        except Exception as exc:
            self._send_error(str(exc))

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
    ):
        super().__init__(daemon=True)
        self.context = LiveStreamContext(device_root, metrics_source=metrics_source, metrics_module=metrics_module)
        self.server = LiveStreamTCPServer((host, port), LiveStreamRequestHandler, self.context)

    def run(self) -> None:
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
