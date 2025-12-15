#!/usr/bin/env python3
import argparse
import struct
import math
import random
import sys
import json
from pathlib import Path
from datetime import datetime

FIRMWARE_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = FIRMWARE_ROOT.parent
SYSADMIN_ROOT = REPO_ROOT / "sysadmin"
DEFAULT_DEVICE_ROOT = REPO_ROOT / "devices" / "local-sim"
SCRIPTS_DIR = SYSADMIN_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.append(str(SCRIPTS_DIR))

import simple_toml

ENTRY_STRUCT = struct.Struct("<I H B B f Q")
HEADER_STRUCT = struct.Struct("<4s B B I Q")
MAGIC = b"DLG2"
VERSION = 1


def load_parameters(path: Path) -> list[dict]:
    data = simple_toml.load(path)
    return data.get("parameters", [])


def load_log_layout(path: Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"Log layout {path} not found. Run gen_log_layout.py first.")
    data = simple_toml.load(path)
    log_section = data.get("log", {})
    entries = log_section.get("parameters", [])
    if not entries:
        raise SystemExit(f"No entries found in log layout {path}")
    return entries


def select_log_parameters(params: list[dict], layout: list[dict]) -> list[dict]:
    by_id = {int(entry["id"]): entry for entry in params}
    by_name = {entry["name"]: entry for entry in params}
    selected: list[dict] = []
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


def prepare_schedule(selected: list[dict]) -> int:
    if not selected:
        raise SystemExit("No enabled log entries found in log layout.")
    base_rate = max(int(math.ceil(entry["requested_rate_hz"])) for entry in selected)
    if base_rate < 1:
        base_rate = 1
    for entry in selected:
        desired = entry["requested_rate_hz"]
        if desired <= 0:
            desired = 1.0
        interval = max(1, int(round(base_rate / desired)))
        entry["interval_cycles"] = interval
        entry["next_cycle"] = 0
        entry["sample_index"] = 0
        entry["actual_rate_hz"] = base_rate / interval
    return base_rate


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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(counter), encoding="utf-8")
    return counter


def simulate_values(param: dict, sample_index: int) -> float:
    name = param["name"]
    t = float(sample_index)
    if name == "cpuLoadPercent":
        return 30.0 + 20.0 * math.sin(t / 8)
    if name == "cpuTemperatureC":
        return 50.0 + 5.0 * math.cos(t / 12)
    if name == "memoryUsagePercent":
        return 45.0 + 10.0 * math.sin(t / 20)
    if name == "diskUsagePercent":
        base = 55.0 + 5.0 * math.cos(t / 25)
        return max(0.0, min(100.0, base + random.uniform(-2, 2)))
    if name == "testCounter":
        return float(sample_index)
    if name == "pBrakeFront":
        return max(0.0, min(120.0, 60.0 + 20.0 * math.sin(t / 5) + random.uniform(-5, 5)))
    if name == "pBrakeRear":
        return max(0.0, min(120.0, 40.0 + 15.0 * math.cos(t / 7) + random.uniform(-5, 5)))
    if name == "bLogManual":
        return 1.0 if (sample_index // 30) % 2 == 0 else 0.0
    return float(param.get("default", 0.0))


def build_metadata(selected: list[dict]) -> bytes:
    meta = []
    for entry in selected:
        p = entry["definition"]
        meta.append(
            {
                "id": int(p["id"]),
                "name": p["name"],
                "unit": p.get("unit", ""),
                "type": p.get("type", "f32"),
                "producer_loop": p.get("producer_loop", "unknown"),
                "producer_source": p.get("producer_source", "unknown"),
                "category": p.get("category", "uncategorized"),
                "log_rate_hz": entry.get("actual_rate_hz", entry.get("requested_rate_hz", 1)),
                "requested_rate_hz": entry.get("requested_rate_hz", 1),
            }
        )
    meta_bytes = json.dumps(meta).encode("utf-8")
    return meta_bytes


def write_log(
    selected: list[dict],
    base_rate_hz: int,
    output_dir: Path,
    counter_path: Path,
    cycles: int,
) -> tuple[Path, int]:
    output_dir.mkdir(parents=True, exist_ok=True)
    abs_counter = next_log_counter(counter_path)
    timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    logfile = output_dir / f"log_{timestamp}_{abs_counter}.dlg"
    entries: list[bytes] = []
    entry_serial = abs_counter
    for cycle in range(cycles):
        ts_us = int((cycle / base_rate_hz) * 1_000_000)
        for entry in selected:
            if cycle < entry["next_cycle"]:
                continue
            param = entry["definition"]
            value = simulate_values(param, entry["sample_index"])
            rate_byte = min(255, max(1, int(round(entry["actual_rate_hz"]))))
            entries.append(
                ENTRY_STRUCT.pack(
                    ts_us,
                    int(param["id"]),
                    rate_byte,
                    0,
                    float(value),
                    entry_serial,
                )
            )
            entry["sample_index"] += 1
            entry["next_cycle"] += entry["interval_cycles"]
            entry_serial += 1
    entry_count = len(entries)
    header = HEADER_STRUCT.pack(MAGIC, VERSION, 0, entry_count, abs_counter)
    metadata_bytes = build_metadata(selected)
    metadata_length = struct.pack("<I", len(metadata_bytes))
    with logfile.open("wb") as fp:
        fp.write(header)
        fp.write(metadata_length)
        fp.write(metadata_bytes)
        fp.writelines(entries)
    return logfile, entry_count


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
    parser.add_argument("--device-root", type=Path, default=DEFAULT_DEVICE_ROOT)
    parser.add_argument("--parameters", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--log-layout", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--counter", type=Path)
    parser.add_argument("--laplist", type=Path)
    parser.add_argument("--cycles", type=int, default=100)
    args = parser.parse_args()

    device_root = args.device_root if args.device_root.is_absolute() else REPO_ROOT / args.device_root
    artefact_dir = device_root / "artefacts" / "active"
    parameters_path = args.parameters or (artefact_dir / "parameters.toml")
    config_path = args.config or (artefact_dir / "config.toml")
    log_layout_path = args.log_layout or (artefact_dir / "log_layout.toml")
    output_dir = args.output_dir or (device_root / "logs")
    counter_path = args.counter or (device_root / "state" / "log_counter.txt")
    laplist_path = args.laplist or (device_root / "logs" / "laplist.toml")

    params = load_parameters(parameters_path)
    if not params:
        raise SystemExit("Parameter file is empty. Run merge_params.py first.")
    layout = load_log_layout(log_layout_path)
    selected = select_log_parameters(params, layout)
    base_rate_hz = prepare_schedule(selected)
    _config = load_config(config_path)
    logfile, entry_count = write_log(selected, base_rate_hz, output_dir, counter_path, args.cycles)
    log_counter = int(counter_path.read_text(encoding="utf-8"))
    update_laplist(logfile, laplist_path, log_counter)
    print(
        f"Created log {logfile} at base_rate={base_rate_hz}Hz with "
        f"{len(selected)} parameters and {entry_count} samples"
    )


if __name__ == "__main__":
    main()
