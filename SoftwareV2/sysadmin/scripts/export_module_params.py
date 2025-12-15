#!/usr/bin/env python3
"""Export module parameters to TOML."""
import argparse
import importlib
import sys
from pathlib import Path

SYSADMIN_ROOT = Path(__file__).resolve().parent.parent
if str(SYSADMIN_ROOT) not in sys.path:
    sys.path.insert(0, str(SYSADMIN_ROOT))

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
default = {default}
"""

BOOL = {True: "true", False: "false"}


def resolve_path(path: Path) -> Path:
    if path.is_absolute():
        return path
    return SYSADMIN_ROOT / path

def serialize(entry: dict) -> str:
    return TEMPLATE.format(
        id=entry["id"],
        name=entry["name"],
        type=entry["type"],
        unit=entry.get("unit", ""),
        producer_loop=entry["producer_loop"],
        producer_source=entry.get("producer_source", "host"),
        max_log_rate_hz=entry.get("max_log_rate_hz", 1),
        writable=BOOL[bool(entry.get("writable", False))],
        loggable=BOOL[bool(entry.get("loggable", True))],
        category=entry.get("category", "uncategorized"),
        default=entry.get("default", 0),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Export module parameters to TOML")
    parser.add_argument("--module", required=True, help="module path, e.g. modules.windows_system")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    module = importlib.import_module(args.module)
    params = getattr(module, "PARAMETERS", None)
    if not params:
        raise SystemExit(f"Module {args.module} does not expose a PARAMETERS list")
    output_path = resolve_path(args.output)
    lines = [serialize(entry) for entry in params]
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Exported {len(params)} parameters from {args.module} -> {output_path}")


if __name__ == "__main__":
    main()
