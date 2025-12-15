#!/usr/bin/env python3
"""Copy selected artefacts (config/log layout) to an existing device sandbox."""
import argparse
import shutil
from pathlib import Path

SYSADMIN_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = SYSADMIN_ROOT.parent


def copy_file(src: Path, dst: Path) -> None:
    if not src.exists():
        raise SystemExit(f"Missing source file: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    print(f"Copied {src} -> {dst}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Push config and/or log layout artefacts to a device sandbox")
    parser.add_argument("--device-root", type=Path, default=REPO_ROOT / "devices" / "local-sim")
    parser.add_argument("--config", action="store_true", help="Copy build/config.toml")
    parser.add_argument("--log-layout", action="store_true", help="Copy build/log_layout.toml")
    args = parser.parse_args()

    if not args.config and not args.log_layout:
        parser.error("Select at least one artefact to copy (--config and/or --log-layout)")

    device_root = args.device_root if args.device_root.is_absolute() else REPO_ROOT / args.device_root
    if not device_root.exists():
        raise SystemExit(f"Device root {device_root} does not exist. Run deploy_project first.")
    target_dir = device_root / "artefacts" / "active"
    source_dir = SYSADMIN_ROOT / "build"

    if args.config:
        copy_file(source_dir / "config.toml", target_dir / "config.toml")
    if args.log_layout:
        copy_file(source_dir / "log_layout.toml", target_dir / "log_layout.toml")


if __name__ == "__main__":
    main()
