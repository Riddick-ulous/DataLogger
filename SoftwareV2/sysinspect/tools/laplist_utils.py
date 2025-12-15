from __future__ import annotations
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

import simple_toml


def load_laplist(path: Path) -> list[dict]:
    if not path.exists():
        return []
    data = simple_toml.load(path)
    return data.get("logs", [])


def format_entry(entry: dict) -> str:
    name = entry.get("path", "unknown")
    counter = entry.get("log_counter", "?")
    size = entry.get("size_bytes", "?")
    return f"[{counter}] {name} ({size} bytes)"
