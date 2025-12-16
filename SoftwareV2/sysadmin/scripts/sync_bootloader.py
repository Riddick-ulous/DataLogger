#!/usr/bin/env python3
"""Copy the firmware network stack (receiver + bootloader + discovery) into a device sandbox."""
import argparse
from pathlib import Path

from sync_runtime import REPO_ROOT, copy_runtime


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync bootloader/network stack into a device runtime")
    parser.add_argument("--device-root", type=Path, default=REPO_ROOT / "devices" / "local-sim")
    args = parser.parse_args()
    device_root = args.device_root if args.device_root.is_absolute() else REPO_ROOT / args.device_root
    target = device_root / "runtime"
    copy_runtime(target)
    print("Bootloader + receiver + discovery scripts are now up to date in the device runtime.")


if __name__ == "__main__":
    main()
