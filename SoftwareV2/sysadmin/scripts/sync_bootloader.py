#!/usr/bin/env python3
"""Copy the firmware network stack (receiver + bootloader + discovery) into a device sandbox."""
import argparse
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config_loader import get_default_project_info, load_project_config  # type: ignore

DEFAULT_PROJECT_NAME, DEFAULT_PROJECT_ROOT = get_default_project_info()
DEFAULT_PROJECT_CFG = load_project_config(DEFAULT_PROJECT_ROOT)
DEFAULT_DEVICE_ROOT = Path(DEFAULT_PROJECT_CFG["project"]["device_root"])
DEFAULT_RUNTIME = DEFAULT_PROJECT_ROOT / "firmware" / "runtime"


def copy_source(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync bootloader/network stack into a device runtime")
    parser.add_argument("--device-root", type=Path, default=DEFAULT_DEVICE_ROOT, help="Device sandbox root (defaults to current project device root)")
    parser.add_argument("--project-root", type=Path, help="Project workspace (defaults to sysadmin config project)")
    parser.add_argument("--source-runtime", type=Path, help="Override runtime source directory explicitly")
    args = parser.parse_args()

    device_root = args.device_root if args.device_root.is_absolute() else REPO_ROOT / args.device_root
    if args.source_runtime:
        source_runtime = args.source_runtime if args.source_runtime.is_absolute() else REPO_ROOT / args.source_runtime
    else:
        project_root = args.project_root if args.project_root else DEFAULT_PROJECT_ROOT
        if not project_root.is_absolute():
            project_root = REPO_ROOT / project_root
        source_runtime = project_root / "firmware" / "runtime"

    if not source_runtime.exists():
        raise SystemExit(f"Runtime source not found: {source_runtime}")

    target = device_root / "runtime"
    copy_source(source_runtime, target)
    print(f"Bootloader + receiver + discovery scripts were copied from {source_runtime} -> {target}.")


if __name__ == "__main__":
    main()
