from __future__ import annotations
from pathlib import Path


def parse_value(raw: str):
    raw = raw.strip()
    if raw.lower() in {"true", "false"}:
        return raw.lower() == "true"
    if raw.startswith("\"") and raw.endswith("\""):
        return raw[1:-1]
    try:
        if "." in raw:
            return float(raw)
        return int(raw)
    except ValueError:
        return raw


def _ensure_container(root: dict, path: str) -> tuple[dict, str]:
    parts = path.split(".")
    current = root
    for part in parts[:-1]:
        current = current.setdefault(part, {})
    return current, parts[-1]


def loads(text: str) -> dict:
    result: dict = {}
    current_obj: dict | None = None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[[") and line.endswith("]]"):
            table = line[2:-2].strip()
            container, key = _ensure_container(result, table)
            container.setdefault(key, [])
            new_obj = {}
            container[key].append(new_obj)
            current_obj = new_obj
            continue
        if line.startswith("[") and line.endswith("]"):
            table = line[1:-1].strip()
            container, key = _ensure_container(result, table)
            current_obj = container.setdefault(key, {})
            continue
        if "=" in line and current_obj is not None:
            key, raw_val = line.split("=", 1)
            current_obj[key.strip()] = parse_value(raw_val)
    return result


def load(path: Path) -> dict:
    return loads(path.read_text(encoding="utf-8"))
