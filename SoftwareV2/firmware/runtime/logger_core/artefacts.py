from __future__ import annotations

from pathlib import Path
from typing import Dict, List

import simple_toml


def load_parameters(path: Path) -> List[dict]:
    """Return canonical parameter definitions from a TOML artefact."""
    data = simple_toml.load(path)
    return data.get("parameters", [])


def load_log_layout(path: Path) -> List[dict]:
    """Read the generated log layout used by the simulator and runtime."""
    if not path.exists():
        raise SystemExit(f"Log layout {path} not found. Run gen_log_layout.py first.")
    data = simple_toml.load(path)
    log_section = data.get("log", {})
    entries = log_section.get("parameters", [])
    if not entries:
        raise SystemExit(f"No entries found in log layout {path}")
    return entries


def load_config(path: Path) -> Dict[str, float]:
    """Return a simple name -> value map from the generated config file."""
    if not path.exists():
        return {}
    data = simple_toml.load(path)
    config_entries = data.get("config", {}).get("parameters", [])
    return {entry["name"]: entry["value"] for entry in config_entries}


def build_gain_offset_map(config: Dict[str, float]) -> Dict[str, tuple[float, float]]:
    """Collect gain/offset pairs from config parameters."""
    gain_offsets: Dict[str, tuple[float, float]] = {}
    for key, value in config.items():
        if key.endswith("Gain"):
            base = key[:-4]
            gain = float(value)
            _, offset = gain_offsets.get(base, (1.0, 0.0))
            gain_offsets[base] = (gain, offset)
        elif key.endswith("Offset"):
            base = key[:-6]
            offset = float(value)
            gain, _ = gain_offsets.get(base, (1.0, 0.0))
            gain_offsets[base] = (gain, offset)
    return gain_offsets


def select_log_parameters(params: List[dict], layout: List[dict]) -> List[dict]:
    """Resolve log layout entries against the canonical parameter list."""
    by_id = {int(entry["id"]): entry for entry in params}
    by_name = {entry["name"]: entry for entry in params}
    selected: List[dict] = []
    for item in layout:
        if not item.get("enabled", True):
            continue
        resolved = None
        if "id" in item:
            resolved = by_id.get(int(item["id"]))
        if resolved is None and "name" in item:
            resolved = by_name.get(item["name"])
        if resolved is None:
            print(f"[warn] layout entry {item.get('name', item.get('id'))} not in parameters file")
            continue
        rate = float(item.get("rate_hz", resolved.get("max_log_rate_hz", 1)))
        if rate <= 0:
            rate = 1.0
        selected.append(
            {
                "definition": resolved,
                "requested_rate_hz": rate,
            }
        )
    return selected
