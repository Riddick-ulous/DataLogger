#!/usr/bin/env python3
import argparse
from pathlib import Path

import simple_toml

SYSADMIN_ROOT = Path(__file__).resolve().parent.parent

TEMPLATE = """
[[parameters]]
id = {id}
name = "{name}"
type = "{type}"
unit = "{unit}"
producer_loop = "{producer_loop}"
producer_source = "{producer_source}"
max_log_rate_hz = {max_log_rate_hz}
writable = {writable}
loggable = {loggable}
category = "{category}"
"""

BOOL = {True: "true", False: "false"}


def resolve_path(path: Path) -> Path:
    if path.is_absolute():
        return path
    return SYSADMIN_ROOT / path

def load_params(path: Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"Missing parameters file: {path}")
    data = simple_toml.load(path)
    return data.get("parameters", [])


def normalize(entry: dict) -> dict:
    defaults = {
        "unit": "",
        "category": "uncategorized",
        "writable": False,
        "loggable": True,
    }
    merged = defaults | entry
    return merged


def write_parameters(params: list[dict], destination: Path) -> None:
    lines: list[str] = []
    for entry in params:
        entry = entry.copy()
        entry["writable"] = BOOL[bool(entry["writable"])]
        entry["loggable"] = BOOL[bool(entry["loggable"])]
        lines.append(
            TEMPLATE.format(
                id=entry["id"],
                name=entry["name"],
                type=entry["type"],
                unit=entry["unit"],
                producer_loop=entry["producer_loop"],
                producer_source=entry["producer_source"],
                max_log_rate_hz=entry["max_log_rate_hz"],
                writable=entry["writable"],
                loggable=entry["loggable"],
                category=entry["category"],
            )
        )
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge pi_params + stm_params into parameters.toml")
    parser.add_argument("--pi", type=Path, default=Path("params/pi_params.toml"))
    parser.add_argument("--stm", type=Path, default=Path("params/stm_params.toml"))
    parser.add_argument("--output", type=Path, default=Path("build/parameters.toml"))
    args = parser.parse_args()

    pi_params = [normalize(p) for p in load_params(resolve_path(args.pi))]
    stm_params = [normalize(p) for p in load_params(resolve_path(args.stm))]
    combined = pi_params + stm_params
    ids = {}
    for entry in combined:
        entry_id = entry["id"]
        if entry_id in ids:
            raise SystemExit(f"Duplicate parameter ID {entry_id} for {entry['name']} and {ids[entry_id]}")
        ids[entry_id] = entry["name"]
    combined.sort(key=lambda e: e["id"])
    output_path = resolve_path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_parameters(combined, output_path)
    print(f"Wrote {len(combined)} parameters to {output_path}")


if __name__ == "__main__":
    main()
