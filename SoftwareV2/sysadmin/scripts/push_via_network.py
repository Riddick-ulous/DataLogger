#!/usr/bin/env python3
import argparse
import hashlib
import json
import socket
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Optional

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from findsys import find_device  # type: ignore  # noqa: E402
from session_state import DEFAULT_SESSIONS_FILE, get_session  # type: ignore  # noqa: E402
from config_loader import load_sysadmin_config  # type: ignore  # noqa: E402


def compute_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_zip_from_dir(source_dir: Path, remote_name: Optional[str] = None) -> tuple[Path, str]:
    source_dir = source_dir.resolve()
    temp = tempfile.NamedTemporaryFile(prefix="runtime_pkg_", suffix=".zip", delete=False)
    temp_path = Path(temp.name)
    temp.close()
    with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in source_dir.rglob("*"):
            archive.write(path, path.relative_to(source_dir))
    remote = remote_name or temp_path.name
    return temp_path, remote


def push_file(host: str, port: int, target: str, source_path: Path, remote_name: str, session: dict) -> dict:
    payload_size = source_path.stat().st_size
    sha256 = compute_sha256(source_path)
    header = {
        "command": "put",
        "target": target,
        "filename": remote_name,
        "size": payload_size,
        "sha256": sha256,
        "session_slot": session["slot"],
        "session_token": session["session_token"],
    }
    with socket.create_connection((host, port)) as sock:
        sock.sendall(json.dumps(header).encode("utf-8") + b"\n")
        with source_path.open("rb") as fp:
            for chunk in iter(lambda: fp.read(65536), b""):
                sock.sendall(chunk)
        response_line = sock.makefile("rb").readline()
    if not response_line:
        raise RuntimeError("Device did not send a response")
    response = json.loads(response_line.decode("utf-8"))
    if response.get("status") != "ok":
        raise RuntimeError(response.get("message", "device reported an error"))
    return response


def main() -> None:
    parser = argparse.ArgumentParser(description="Push files into the device network receiver")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--target", default="artefact", help="artefact/config/logs/state/runtime")
    parser.add_argument("--file", type=Path, help="Source file to send")
    parser.add_argument("--zip-dir", type=Path, help="Zip a directory before sending (use for runtime)")
    parser.add_argument("--remote-name", help="Override filename used on the device")
    parser.add_argument("--device", help="Alias/ID from findsys registry (overrides --host/--port)")
    parser.add_argument("--registry", type=Path)
    parser.add_argument(
        "--sessions-file",
        type=Path,
        default=DEFAULT_SESSIONS_FILE,
        help="Session cache with active device connections",
    )
    parser.add_argument("--session-slot", type=int, help="Session slot (only if --device is omitted)")
    parser.add_argument("--session-token", help="Session token (only if --device is omitted)")
    args = parser.parse_args()

    if not args.file and not args.zip_dir:
        raise SystemExit("You must provide --file or --zip-dir.")
    sysadmin_config = load_sysadmin_config()
    temp_zip: Optional[Path] = None
    source_path: Path
    remote_name: str
    if args.zip_dir:
        temp_zip, remote = create_zip_from_dir(args.zip_dir, args.remote_name)
        source_path = temp_zip
        remote_name = remote
    else:
        if args.file is None:
            raise SystemExit("--file required unless --zip-dir is used.")
        source_path = args.file.resolve()
        remote_name = args.remote_name or source_path.name
    session: Optional[dict] = None
    sessions_path = args.sessions_file if args.sessions_file.is_absolute() else Path.cwd() / args.sessions_file
    registry_value = args.registry if args.registry else Path(sysadmin_config["paths"]["registry"])
    registry_path = registry_value if registry_value.is_absolute() else Path.cwd() / registry_value

    if args.device:
        entry = find_device(registry_path, args.device)
        if not entry:
            raise SystemExit(f"Device '{args.device}' not found in {registry_path}")
        host = entry.get("ip") if entry.get("ip") not in {"n/a", ""} else entry.get("host_ip", args.host or sysadmin_config["network"]["default_host"])
        port = int(entry.get("port", args.port or sysadmin_config["network"]["control_port"]))
        device_id = entry.get("device_id", args.device)
        session = get_session(device_id, sessions_path)
        if not session:
            raise SystemExit(f"No active session for device '{device_id}'. Run device_control.py connect first.")
        print(f"[info] resolved device {args.device} -> {host}:{port} (slot {session['slot']})")
    else:
        host = args.host or sysadmin_config["network"]["default_host"]
        port = args.port or sysadmin_config["network"]["control_port"]
        if args.session_slot is None or not args.session_token:
            raise SystemExit("Session credentials required when --device is omitted.")
        session = {"slot": args.session_slot, "session_token": args.session_token}

    if session is None:
        raise SystemExit("Session credentials missing.")

    try:
        response = push_file(host, port, args.target, source_path, remote_name, session)
        print(f"Transfer successful: {response.get('message','ok')}")
    except RuntimeError as exc:
        print(f"[error] {exc}")
        sys.exit(1)
    finally:
        if temp_zip and temp_zip.exists():
            temp_zip.unlink()


if __name__ == "__main__":
    main()
