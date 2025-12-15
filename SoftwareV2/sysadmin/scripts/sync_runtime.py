#!/usr/bin/env python3
"""Sync firmware runtime sources into a device sandbox."""
import argparse
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
FIRMWARE_RUNTIME = REPO_ROOT / "firmware" / "runtime"


def copy_runtime(destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(FIRMWARE_RUNTIME, destination)
    print(f"Copied runtime -> {destination}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy firmware/runtime into a device directory")
    parser.add_argument("--device-root", type=Path, default=REPO_ROOT / "devices" / "local-sim")
    args = parser.parse_args()

    device_root = args.device_root if args.device_root.is_absolute() else REPO_ROOT / args.device_root
    device_root.mkdir(parents=True, exist_ok=True)
    target = device_root / "runtime"
    copy_runtime(target)
    print("Run the simulator via:")
    print(f"  python {target / 'simulate_logging.py'} --device-root {device_root}")


if __name__ == "__main__":
    main()
