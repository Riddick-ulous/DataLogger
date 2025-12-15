#!/usr/bin/env python3
"""Interactive helper to inspect downloaded logs."""
import argparse
import json
import struct
import subprocess
from pathlib import Path
from typing import Optional

TOOLS_DIR = Path(__file__).resolve().parent
LOGS_ROOT = TOOLS_DIR.parent / "logs" / "local-sim"
HEADER_STRUCT = struct.Struct("<4s B B I Q")


def list_logs(log_dir: Path) -> list[Path]:
    return sorted(log_dir.glob("*.dlg"))


def prompt_selection(logs: list[Path]) -> Optional[Path]:
    for idx, log_path in enumerate(logs, start=1):
        size = log_path.stat().st_size
        print(f"{idx:>2}: {log_path.name} ({size} bytes)")
    while True:
        choice = input("Select log number (or 'q' to quit): ").strip()
        if not choice or choice.lower() == "q":
            return None
        try:
            idx = int(choice)
        except ValueError:
            print("Please enter a valid number.")
            continue
        if 1 <= idx <= len(logs):
            return logs[idx - 1]
        print("Index out of range.")


def load_metadata(log_path: Path) -> list[dict]:
    with log_path.open("rb") as fp:
        header = fp.read(HEADER_STRUCT.size)
        if len(header) != HEADER_STRUCT.size:
            return []
        magic, *_ = HEADER_STRUCT.unpack(header)
        if magic != b"DLG2":
            return []
        meta_len_data = fp.read(4)
        if len(meta_len_data) != 4:
            return []
        (meta_len,) = struct.unpack("<I", meta_len_data)
        metadata = json.loads(fp.read(meta_len).decode("utf-8"))
    return metadata


def prompt_parameter(metadata: list[dict]) -> Optional[str]:
    if not metadata:
        print("No metadata available.")
        return None
    print("Parameters:")
    for idx, meta in enumerate(metadata, start=1):
        unit = meta.get("unit", "")
        print(f"{idx:>2}: {meta['name']} (id={meta['id']}, unit={unit})")
    while True:
        choice = input("Select parameter by number or name (enter to skip): ").strip()
        if not choice or choice.lower() == "q":
            return None
        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(metadata):
                return metadata[idx - 1]["name"]
            print("Index out of range.")
            continue
        for meta in metadata:
            if meta["name"] == choice:
                return meta["name"]
        print("Parameter not found, try again.")


def view_time_series(log_path: Path, param_name: str) -> None:
    print(f"Displaying time series for {param_name}")
    subprocess.run(
        ["python", "view_log.py", str(log_path), "--param", param_name, "--limit", "0"],
        cwd=TOOLS_DIR,
        check=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect logs stored under sysinspect/logs")
    parser.add_argument("--logs-dir", type=Path, default=LOGS_ROOT, help="Directory with downloaded .dlg files")
    parser.add_argument("--auto-latest", action="store_true", help="Inspect newest log without prompting")
    parser.add_argument("--no-series", action="store_true", help="Skip parameter time-series prompt")
    args = parser.parse_args()

    logs_dir = args.logs_dir if args.logs_dir.is_absolute() else Path.cwd() / args.logs_dir
    logs_dir.mkdir(parents=True, exist_ok=True)
    logs = list_logs(logs_dir)
    if not logs:
        print(f"No .dlg files found in {logs_dir}")
        return
    if args.auto_latest or len(logs) == 1:
        target = logs[-1]
    else:
        target = prompt_selection(logs)
        if target is None:
            print("No selection made.")
            return
    print(f"Inspecting {target}")
    subprocess.run(
        ["python", "inspect_log.py", str(target)],
        cwd=TOOLS_DIR,
        check=True,
    )

    if not args.no_series:
        metadata = load_metadata(target)
        param_name = prompt_parameter(metadata)
        if param_name:
            view_time_series(target, param_name)


if __name__ == "__main__":
    main()
