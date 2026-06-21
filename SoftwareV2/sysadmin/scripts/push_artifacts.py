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


def copy_optional_file(src: Path, dst: Path) -> None:
    if not src.exists():
        print(f"Skipped missing optional file: {src}")
        return
    copy_file(src, dst)


def copy_directory_files(src_dir: Path, dst_dir: Path, pattern: str = "*") -> None:
    if not src_dir.exists():
        print(f"Skipped missing optional directory: {src_dir}")
        return
    copied = 0
    for src in src_dir.glob(pattern):
        if not src.is_file():
            continue
        copy_file(src, dst_dir / src.name)
        copied += 1
    if copied == 0:
        print(f"No files matched {src_dir / pattern}")


def copy_dbc_can_live_artifacts(project_root: Path, target_dir: Path) -> None:
    """Copy the normal DBC/CAN/live workflow artefacts into an active artefact dir."""
    copy_optional_file(project_root / "artefacts" / "dbc_registry.toml", target_dir / "dbc_registry.toml")
    copy_directory_files(project_root / "artefacts" / "dbc", target_dir / "dbc", "*.dbc")
    copy_file(project_root / "artefacts" / "can_signal_catalog.toml", target_dir / "can_signal_catalog.toml")
    copy_file(project_root / "artefacts" / "can_config.toml", target_dir / "can_config.toml")
    copy_file(project_root / "artefacts" / "can_routing_config.toml", target_dir / "can_routing_config.toml")
    copy_file(project_root / "artefacts" / "live_layout.toml", target_dir / "live_layout.toml")


def push_project_artifacts(device_root: Path, project_root: Path, *, include_stm_io: bool = False) -> None:
    device_root = device_root if device_root.is_absolute() else REPO_ROOT / device_root
    project_root = project_root if project_root.is_absolute() else REPO_ROOT / project_root
    if not device_root.exists():
        raise FileNotFoundError(f"Device root {device_root} does not exist. Run deploy_project first.")
    target_dir = device_root / "artefacts" / "active"
    if include_stm_io:
        copy_file(project_root / "artefacts" / "stm_io_config.toml", target_dir / "stm_io_config.toml")
    copy_dbc_can_live_artifacts(project_root, target_dir)
    print("Note: CAN routing/config changes are applied on runtime start or explicit routing apply.")
    print("Note: Live layout changes affect SysAdmin/GUI workflow; push dynamic tables separately for the device live stream.")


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
    parser.add_argument("--dbc-registry", action="store_true", help="Copy project artefacts/dbc_registry.toml")
    parser.add_argument("--dbc-files", action="store_true", help="Copy project artefacts/dbc/*.dbc")
    parser.add_argument("--can-all", action="store_true", help="Copy all CAN/DBC artefacts")
    parser.add_argument("--live-layout", action="store_true", help="Copy project artefacts/live_layout.toml")
    parser.add_argument("--all-project-artifacts", action="store_true", help="Copy STM IO, CAN/DBC and live layout artefacts")
    args = parser.parse_args()

    if args.can_all or args.all_project_artifacts:
        args.can_catalog = True
        args.can_config = True
        args.can_routing = True
        args.dbc_registry = True
        args.dbc_files = True
    if args.all_project_artifacts:
        args.stm_io = True
        args.live_layout = True

    selected = [
        args.config,
        args.log_layout,
        args.stm_io,
        args.can_catalog,
        args.can_config,
        args.can_routing,
        args.dbc_registry,
        args.dbc_files,
        args.live_layout,
    ]
    if not any(selected):
        parser.error(
            "Select at least one artefact to copy (--config, --log-layout, --stm-io, "
            "--can-catalog, --can-config, --can-routing, --dbc-registry, --dbc-files, "
            "--can-all, --live-layout and/or --all-project-artifacts)"
        )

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
    if args.dbc_registry:
        copy_optional_file(project_root / "artefacts" / "dbc_registry.toml", target_dir / "dbc_registry.toml")
    if args.dbc_files:
        copy_directory_files(project_root / "artefacts" / "dbc", target_dir / "dbc", "*.dbc")
    if args.live_layout:
        copy_file(project_root / "artefacts" / "live_layout.toml", target_dir / "live_layout.toml")
    if args.can_catalog or args.can_config or args.can_routing or args.dbc_registry or args.dbc_files:
        print("Note: CAN routing/config changes are applied on runtime start or explicit routing apply.")
    if args.live_layout:
        print("Note: Live layout changes affect SysAdmin/GUI workflow; push dynamic tables separately for the device live stream.")


if __name__ == "__main__":
    main()
