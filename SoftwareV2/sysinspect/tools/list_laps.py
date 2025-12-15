#!/usr/bin/env python3
"""List lap entries from a device laplist."""
import argparse
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEVICE_ROOT = REPO_ROOT / "devices" / "local-sim"

import laplist_utils


def main() -> None:
    parser = argparse.ArgumentParser(description="List logs known to a device")
    parser.add_argument("--laplist", type=Path, default=DEVICE_ROOT / "logs" / "laplist.toml")
    args = parser.parse_args()

    entries = laplist_utils.load_laplist(args.laplist)
    if not entries:
        print(f"No entries found in {args.laplist}")
        return
    print(f"Laplist: {args.laplist}")
    for idx, entry in enumerate(entries, start=1):
        print(f"{idx:>2}: {laplist_utils.format_entry(entry)}")


if __name__ == "__main__":
    main()
