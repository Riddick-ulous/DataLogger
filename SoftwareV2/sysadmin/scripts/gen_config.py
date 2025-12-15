#!/usr/bin/env python3
import argparse
from pathlib import Path

import simple_toml

SYSADMIN_ROOT = Path(__file__).resolve().parent.parent

HEADER = """
[config]
version = 1

"""

def resolve_path(path: Path) -> Path:
    if path.is_absolute():
        return path
    return SYSADMIN_ROOT / path


def load_parameters(path: Path) -> list[dict]:
    data = simple_toml.load(path)
    return data.get("parameters", [])


def format_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate config.toml with writable defaults")
    parser.add_argument("--parameters", type=Path, default=Path("build/parameters.toml"))
    parser.add_argument("--output", type=Path, default=Path("build/config.toml"))
    args = parser.parse_args()

    params = load_parameters(resolve_path(args.parameters))
    writable = [p for p in params if p.get("writable", False)]
    lines = [HEADER]
    for entry in writable:
        name = entry["name"]
        default = entry.get("default", 0)
        lines.append(f"[[config.parameters]]\nname = \"{name}\"\nvalue = {format_value(default)}\n")
    output_path = resolve_path(args.output)
    output_path.write_text("".join(lines), encoding="utf-8")
    print(f"Wrote {len(writable)} writable defaults to {output_path}")


if __name__ == "__main__":
    main()
