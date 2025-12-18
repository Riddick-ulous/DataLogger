from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple

SCRIPT_PATH = Path(__file__).resolve()
SYSADMIN_ROOT = SCRIPT_PATH.parent.parent
REPO_ROOT = SYSADMIN_ROOT.parent
SYSADMIN_SCRIPTS = SYSADMIN_ROOT / "scripts"
DEFAULT_REGISTRY = REPO_ROOT / "sysadmin" / "state" / "findsys_devices.toml"
DEVICES_DIR = REPO_ROOT / "devices"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import simple_toml  # type: ignore

_findsys_started = False


def resolve_path(path: Path) -> Path:
    return path if path.is_absolute() else REPO_ROOT / path


def _registry_recent(path: Path, freshness: float = 2.5) -> bool:
    if not path.exists():
        return False
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return False
    return (time.time() - mtime) < freshness


def start_findsys_monitor(output_path: Path, devices_dir: Optional[Path] = None) -> None:
    """Launch the findsys monitor once per session (unless a recent instance is already updating the registry)."""
    global _findsys_started
    output_path = resolve_path(output_path)
    if _findsys_started:
        return
    if _registry_recent(output_path):
        # Registry is being updated right now -> assume another monitor instance is alive.
        return
    cmd = [
        sys.executable,
        str(SYSADMIN_SCRIPTS / "findsys.py"),
        "--output",
        str(output_path),
    ]
    if devices_dir:
        cmd.extend(["--devices-dir", str(resolve_path(devices_dir))])
    creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) if os.name == "nt" else 0
    subprocess.Popen(cmd, creationflags=creationflags)
    _findsys_started = True


def load_registry_entries(registry_path: Path) -> List[dict]:
    """Load device entries from the shared registry."""
    registry_path = resolve_path(registry_path)
    if not registry_path.exists():
        return []
    data = simple_toml.load(registry_path)
    return data.get("devices", [])


def summarize_slots(slots: List[dict]) -> str:
    if not slots:
        return "n/a"
    free = sum(1 for slot in slots if not slot.get("occupied"))
    total = len(slots)
    in_use = []
    for slot in slots:
        if slot.get("occupied"):
            label = slot.get("label") or f"slot{slot.get('id')}"
            client = slot.get("client_id", "unknown")
            in_use.append(f"{label}->{client}")
    text = f"{free}/{total} free"
    if in_use:
        text += f" (in use: {', '.join(in_use)})"
    return text


def prompt_for_device(registry_path: Path, allow_skip: bool = False) -> Tuple[Optional[str], Optional[dict]]:
    entries = load_registry_entries(registry_path)
    if not entries:
        print(f"[warn] no devices found in {resolve_path(registry_path)}")
        return None, None
    print("\nAvailable devices:")
    for idx, entry in enumerate(entries, 1):
        alias = entry.get("alias", entry.get("device_id", f"device{idx}"))
        runtime = entry.get("log_state", "unknown")
        boot = "BOOT" if entry.get("boot_mode_active") else ("REQ" if entry.get("boot_mode_request") else runtime.upper())
        slots = summarize_slots(entry.get("slots", []))
        print(f"{idx}. {alias} ({entry.get('ip','n/a')}:{entry.get('port',9030)}) runtime={runtime} boot={boot} slots={slots}")
    prompt = "Select device [1]: " if not allow_skip else "Select device [Enter to skip]: "
    choice = input(prompt).strip()
    if allow_skip and not choice:
        return None, None
    idx = int(choice) - 1 if choice else 0
    idx = max(0, min(idx, len(entries) - 1))
    entry = entries[idx]
    alias = entry.get("alias") or entry.get("device_id")
    return alias, entry


def resolve_device_root(alias: str) -> Path:
    return DEVICES_DIR / alias
