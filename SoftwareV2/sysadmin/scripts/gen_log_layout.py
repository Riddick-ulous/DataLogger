#!/usr/bin/env python3
import argparse
from pathlib import Path

import simple_toml

SYSADMIN_ROOT = Path(__file__).resolve().parent.parent

HEADER = """[log]
version = 1

"""


def resolve_path(path: Path) -> Path:
    if path.is_absolute():
        return path
    return SYSADMIN_ROOT / path


def load_parameters(path: Path) -> list[dict]:
    data = simple_toml.load(path)
    return data.get("parameters", [])


def as_string(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("\"", "\\\"")
    return f"\"{escaped}\""


def append_entry(lines: list[str], param: dict) -> None:
    lines.append("[[log.parameters]]\n")
    lines.append(f"id = {int(param['id'])}\n")
    lines.append(f"name = {as_string(param['name'])}\n")
    rate = int(param.get("max_log_rate_hz", 1))
    if rate < 1:
        rate = 1
    lines.append(f"rate_hz = {rate}\n")
    enabled = "true" if param.get("loggable", True) else "false"
    lines.append(f"enabled = {enabled}\n")
    if "producer_loop" in param:
        lines.append(f"producer_loop = {as_string(param['producer_loop'])}\n")
    if "producer_source" in param:
        lines.append(f"producer_source = {as_string(param['producer_source'])}\n")
    if "category" in param:
        lines.append(f"category = {as_string(param['category'])}\n")
    lines.append("\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate log layout file from parameters")
    parser.add_argument("--parameters", type=Path, default=Path("build/parameters.toml"))
    parser.add_argument("--output", type=Path, default=Path("build/log_layout.toml"))
    args = parser.parse_args()

    params = load_parameters(resolve_path(args.parameters))
    loggable = [p for p in params if p.get("loggable", True)]
    if not loggable:
        raise SystemExit("No loggable parameters available. Run merge_params.py first.")
    lines: list[str] = [HEADER]
    for param in loggable:
        append_entry(lines, param)
    output_path = resolve_path(args.output)
    output_path.write_text("".join(lines), encoding="utf-8")
    print(f"Wrote {len(loggable)} log entries to {output_path}")


if __name__ == "__main__":
    main()
