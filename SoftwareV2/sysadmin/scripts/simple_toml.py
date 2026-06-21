from __future__ import annotations
from pathlib import Path


def _split_top_level(raw: str) -> list[str]:
    items: list[str] = []
    depth = 0
    in_string = False
    escaped = False
    current: list[str] = []
    for ch in raw:
        if in_string:
            current.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == "\"":
                in_string = False
            continue
        if ch == "\"":
            in_string = True
            current.append(ch)
            continue
        if ch == "," and depth == 0:
            items.append("".join(current).strip())
            current = []
            continue
        if ch in "{[":
            depth += 1
        elif ch in "}]":
            depth = max(0, depth - 1)
        current.append(ch)
    if current:
        items.append("".join(current).strip())
    return [item for item in items if item]


def parse_value(raw: str):
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        if not inner:
            return []
        return [parse_value(item) for item in _split_top_level(inner)]
    if raw.startswith("{") and raw.endswith("}"):
        inner = raw[1:-1].strip()
        if not inner:
            return {}
        items = _split_top_level(inner)
        result = {}
        for item in items:
            if "=" not in item:
                continue
            key, value = item.split("=", 1)
            result[key.strip()] = parse_value(value)
        return result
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


def _resolve_parent(root: dict, path: str) -> tuple[dict, str]:
    parts = path.split(".")
    current = root
    for part in parts[:-1]:
        value = current.setdefault(part, {})
        if isinstance(value, list):
            if not value:
                value.append({})
            current = value[-1]
        else:
            current = value
    return current, parts[-1]


def loads(text: str) -> dict:
    result: dict = {}
    current_obj: dict | None = result
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[[") and line.endswith("]]"):
            table = line[2:-2].strip()
            parent, key = _resolve_parent(result, table)
            array = parent.setdefault(key, [])
            if not isinstance(array, list):
                raise ValueError(f"TOML key '{table}' is not an array.")
            new_obj = {}
            array.append(new_obj)
            current_obj = new_obj
            continue
        if line.startswith("[") and line.endswith("]"):
            table = line[1:-1].strip()
            parent, key = _resolve_parent(result, table)
            table_obj = parent.setdefault(key, {})
            if isinstance(table_obj, list):
                if not table_obj:
                    table_obj.append({})
                current_obj = table_obj[-1]
            else:
                current_obj = table_obj
            continue
        if "=" in line and current_obj is not None:
            key, raw_val = line.split("=", 1)
            current_obj[key.strip()] = parse_value(raw_val)
        elif "=" in line:
            key, raw_val = line.split("=", 1)
            result.setdefault(key.strip(), parse_value(raw_val))
    return result


def load(path: Path) -> dict:
    return loads(path.read_text(encoding="utf-8"))
