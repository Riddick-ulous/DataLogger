from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict


def stm_status_path(device_root: Path) -> Path:
    return device_root / "state" / "stm_status.json"


def load_stm_status(device_root: Path) -> Dict[str, Any]:
    path = stm_status_path(device_root)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def save_stm_status(device_root: Path, status: Dict[str, Any]) -> None:
    path = stm_status_path(device_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(status, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)
