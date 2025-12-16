#!/usr/bin/env python3
"""Copy the firmware network stack (receiver + bootloader + discovery) into a device sandbox."""
import argparse
import shutil
from pathlib import Path

from sync_runtime import REPO_ROOT, FIRMWARE_RUNTIME


def copy_source(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync bootloader/network stack into a device runtime")
    parser.add_argument("--device-root", type=Path, default=REPO_ROOT / "devices" / "local-sim")
    parser.add_argument("--source-runtime", type=Path, help="Override firmware runtime source (defaults to repo runtime)")
    args = parser.parse_args()

    device_root = args.device_root if args.device_root.is_absolute() else REPO_ROOT / args.device_root
    if args.source_runtime:
        source_runtime = args.source_runtime if args.source_runtime.is_absolute() else REPO_ROOT / args.source_runtime
    else:
        source_runtime = FIRMWARE_RUNTIME

    target = device_root / "runtime"
    copy_source(source_runtime, target)
    print(f"Bootloader + receiver + discovery scripts were copied from {source_runtime} -> {target}.")


if __name__ == "__main__":
    main()
