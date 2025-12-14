#!/usr/bin/env python3
import argparse
import struct
import math
import random
import sys
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.append(str(SCRIPTS_DIR))

import simple_toml

ENTRY_STRUCT = struct.Struct("<I H B B f Q")
HEADER_STRUCT = struct.Struct("<4s B B I Q")
MAGIC = b"DLG2"
VERSION = 1


def load_parameters(path: Path) -> list[dict]:
    data = simple_toml.load(path)
    return [p for p in data.get("parameters", []) if p.get("loggable", True)]


def load_config(path: Path) -> dict:
    if not path.exists():
        return {}
    data = simple_toml.load(path)
    config_entries = data.get("config", {}).get("parameters", [])
    return {entry["name"]: entry["value"] for entry in config_entries}


def next_log_counter(path: Path) -> int:
    counter = 0
    if path.exists():
        counter = int(path.read_text(encoding="utf-8").strip() or 0)
    counter += 1
    path.write_text(str(counter), encoding="utf-8")
    return counter


def simulate_values(param: dict, cycle: int) -> float:
    name = param["name"]
    if name == "nEngineSpeed":
        return 1200.0 + 200.0 * math.sin(cycle / 10)
    if name == "pOil":
        return 3.5 + 0.2 * math.cos(cycle / 25)
    if name == "bLogManual":
        return 1.0 if (cycle // 30) % 2 == 0 else 0.0
    if name == "pBrakeFront":
        return max(0.0, min(120.0, 60.0 + 20.0 * math.sin(cycle / 5) + random.uniform(-5, 5)))
    if name == "pBrakeRear":
        return max(0.0, min(120.0, 40.0 + 15.0 * math.cos(cycle / 7) + random.uniform(-5, 5)))
    return float(param.get("default", 0.0))


def write_log(params: list[dict], output_dir: Path, counter_path: Path, cycles: int) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    abs_counter = next_log_counter(counter_path)
    timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    logfile = output_dir / f"log_{timestamp}_{abs_counter}.dlg"
    entries: list[bytes] = []
    rate_lookup = {p["name"]: int(p.get("max_log_rate_hz", 1)) for p in params}
    for cycle in range(cycles):
        ts_us = cycle * 1000
        for param in params:
            value = simulate_values(param, cycle)
            entries.append(
                ENTRY_STRUCT.pack(
                    ts_us,
                    int(param["id"]),
                    min(255, rate_lookup[param["name"]]),
                    0,
                    float(value),
                    abs_counter + cycle,
                )
            )
    header = HEADER_STRUCT.pack(MAGIC, VERSION, 0, len(entries), abs_counter)
    with logfile.open("wb") as fp:
        fp.write(header)
        fp.writelines(entries)
    return logfile


def update_laplist(logfile: Path, laplist: Path, log_counter: int) -> None:
    laplist.parent.mkdir(parents=True, exist_ok=True)
    line = (
        "[[logs]]\n"
        f"path = \"{logfile.as_posix()}\"\n"
        f"log_counter = {log_counter}\n"
        f"size_bytes = {logfile.stat().st_size}\n\n"
    )
    with laplist.open("a", encoding="utf-8") as fp:
        fp.write(line)


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate logging runtime")
    parser.add_argument("--parameters", type=Path, default=Path("build/parameters.toml"))
    parser.add_argument("--config", type=Path, default=Path("build/config.toml"))
    parser.add_argument("--output-dir", type=Path, default=Path("logs"))
    parser.add_argument("--counter", type=Path, default=Path("build/log_counter.txt"))
    parser.add_argument("--laplist", type=Path, default=Path("logs/laplist.toml"))
    parser.add_argument("--cycles", type=int, default=100)
    args = parser.parse_args()

    params = load_parameters(args.parameters)
    if not params:
        raise SystemExit("No loggable parameters found. Run merge_params.py first.")
    logfile = write_log(params, args.output_dir, args.counter, args.cycles)
    log_counter = int(args.counter.read_text(encoding="utf-8"))
    update_laplist(logfile, args.laplist, log_counter)
    print(f"Created log {logfile} with {len(params)*args.cycles} entries")


if __name__ == "__main__":
    main()
