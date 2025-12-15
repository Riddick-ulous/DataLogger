#!/usr/bin/env python3
"""Download one or more logs from the firmware sandbox into sysinspect/logs."""
import argparse
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEVICE_ROOT = REPO_ROOT / "devices" / "local-sim"
SYSINSPECT_ROOT = REPO_ROOT / "sysinspect"

import laplist_utils


def choose_entries(entries: list[dict], mode: str) -> list[dict]:
    if mode == "latest":
        return entries[-1:] if entries else []
    if mode == "all":
        return entries
    print("Available logs:")
    for idx, entry in enumerate(entries, start=1):
        print(f"{idx:>2}: {laplist_utils.format_entry(entry)}")
    selection = input("Select entries (comma-separated indices): ").strip()
    if not selection:
        return []
    chosen = []
    for part in selection.replace(",", " ").split():
        try:
            idx = int(part)
        except ValueError:
            continue
        if 1 <= idx <= len(entries):
            chosen.append(entries[idx - 1])
    return chosen


def copy_log(entry: dict, destination: Path) -> None:
    src = Path(entry["path"])
    destination.mkdir(parents=True, exist_ok=True)
    dst = destination / src.name
    shutil.copy2(src, dst)
    json_src = src.with_suffix(".json")
    if json_src.exists():
        shutil.copy2(json_src, destination / json_src.name)
    print(f"Copied {src} -> {dst}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Download logs from the firmware sandbox")
    parser.add_argument("--laplist", type=Path, default=DEVICE_ROOT / "logs" / "laplist.toml")
    parser.add_argument("--dest", type=Path, default=SYSINSPECT_ROOT / "logs" / "local-sim")
    parser.add_argument("--mode", choices=["prompt", "latest", "all"], default="prompt")
    args = parser.parse_args()

    entries = laplist_utils.load_laplist(args.laplist)
    if not entries:
        print("No logs available to download.")
        return
    selected = choose_entries(entries, args.mode)
    if not selected:
        print("No entries selected.")
        return
    for entry in selected:
        copy_log(entry, args.dest)


if __name__ == "__main__":
    main()
