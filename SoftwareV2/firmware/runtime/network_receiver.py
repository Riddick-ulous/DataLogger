#!/usr/bin/env python3
import argparse
import json
import socketserver
from pathlib import Path
from typing import Optional

try:  # pragma: no cover - prefer package import when available
    from .bootloader import Bootloader
except ImportError:  # pragma: no cover - fallback when run as script
    from bootloader import Bootloader
from device_state import update_network_info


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


class DeviceContext:
    def __init__(self, device_root: Path):
        self.device_root = device_root
        self.bootloader = Bootloader(device_root)
        self.log_path = device_root / "state" / "network_receiver.log"
        self.inbox_dir = device_root / "network_inbox"
        self.inbox_dir.mkdir(parents=True, exist_ok=True)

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
            temp_path = context.inbox_dir / f"incoming_{filename}"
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
                try:
                    staged = context.bootloader.stage_package(temp_path, sha256, filename)
                    context.bootloader.apply_runtime_package(staged)
                    write_response(self, "ok", f"runtime updated from {filename}")
                except Exception as exc:  # pragma: no cover
                    write_response(self, "error", f"bootloader failed: {exc}")
                finally:
                    temp_path.unlink(missing_ok=True)  # type: ignore[attr-defined]
            else:
                destination_dir = context.resolve_destination(target)
                destination_dir.mkdir(parents=True, exist_ok=True)
                dest_path = destination_dir / filename
                temp_path.replace(dest_path)
                context.log(f"Stored {filename} -> {dest_path} ({target})")
                write_response(self, "ok", f"stored {filename}", {"path": dest_path.as_posix()})


class DeviceServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass, context: DeviceContext):
        super().__init__(server_address, RequestHandlerClass)
        self.context = context


def main() -> None:
    parser = argparse.ArgumentParser(description="Device network receiver prototype")
    parser.add_argument("--device-root", type=Path, default=Path("devices/local-sim"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9030)
    args = parser.parse_args()
    device_root = args.device_root if args.device_root.is_absolute() else Path.cwd() / args.device_root
    context = DeviceContext(device_root)
    context.set_receiver_status("online", host=args.host, port=args.port)
    with DeviceServer((args.host, args.port), TransferRequestHandler, context) as server:
        print(f"[receiver] listening on {args.host}:{args.port} for device-root {device_root}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("[receiver] shutting down")
        finally:
            context.set_receiver_status("offline")


if __name__ == "__main__":
    main()
