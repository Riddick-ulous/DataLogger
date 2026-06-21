#!/usr/bin/env python3
"""Copy selected artefacts to an existing device sandbox."""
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
    parser = argparse.ArgumentParser(description="Push selected artefacts to a device sandbox")
    parser.add_argument("--device-root", type=Path, default=REPO_ROOT / "devices" / "local-sim")
    parser.add_argument("--project-root", type=Path, default=REPO_ROOT / "projects" / "PICU_A100")
    parser.add_argument("--config", action="store_true", help="Copy build/config.toml")
    parser.add_argument("--log-layout", action="store_true", help="Copy build/log_layout.toml")
    parser.add_argument("--stm-io", action="store_true", help="Copy project artefacts/stm_io_config.toml")
    parser.add_argument("--can-catalog", action="store_true", help="Copy project artefacts/can_signal_catalog.toml")
    parser.add_argument("--can-config", action="store_true", help="Copy project artefacts/can_config.toml")
    parser.add_argument("--can-routing", action="store_true", help="Copy project artefacts/can_routing_config.toml")
    args = parser.parse_args()

    if not args.config and not args.log_layout and not args.stm_io and not args.can_catalog and not args.can_config and not args.can_routing:
        parser.error("Select at least one artefact to copy (--config, --log-layout, --stm-io, --can-catalog, --can-config and/or --can-routing)")

    device_root = args.device_root if args.device_root.is_absolute() else REPO_ROOT / args.device_root
    if not device_root.exists():
        raise SystemExit(f"Device root {device_root} does not exist. Run deploy_project first.")
    target_dir = device_root / "artefacts" / "active"
    source_dir = SYSADMIN_ROOT / "build"
    project_root = args.project_root if args.project_root.is_absolute() else REPO_ROOT / args.project_root

    if args.config:
        copy_file(source_dir / "config.toml", target_dir / "config.toml")
    if args.log_layout:
        copy_file(source_dir / "log_layout.toml", target_dir / "log_layout.toml")
    if args.stm_io:
        copy_file(project_root / "artefacts" / "stm_io_config.toml", target_dir / "stm_io_config.toml")
    if args.can_catalog:
        copy_file(project_root / "artefacts" / "can_signal_catalog.toml", target_dir / "can_signal_catalog.toml")
    if args.can_config:
        copy_file(project_root / "artefacts" / "can_config.toml", target_dir / "can_config.toml")
    if args.can_routing:
        copy_file(project_root / "artefacts" / "can_routing_config.toml", target_dir / "can_routing_config.toml")


if __name__ == "__main__":
    main()
