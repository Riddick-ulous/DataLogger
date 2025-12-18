#!/usr/bin/env python3
"""Sync project runtime sources into a device sandbox."""
import argparse
import shutil
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PROJECTS_DIR = REPO_ROOT / "projects"
DEFAULT_PROJECT = "PICU_A100"


def resolve_runtime_root(project_root: Optional[Path], runtime_root: Optional[Path]) -> Path:
    if runtime_root:
        return runtime_root if runtime_root.is_absolute() else REPO_ROOT / runtime_root
    if project_root:
        root = project_root if project_root.is_absolute() else REPO_ROOT / project_root
    else:
        root = PROJECTS_DIR / DEFAULT_PROJECT
    return root / "firmware" / "runtime"


def copy_runtime(source: Path, destination: Path) -> None:
    if not source.exists():
        raise SystemExit(f"Runtime source not found: {source}")
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)
    print(f"Copied runtime -> {destination}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy a project runtime into a device directory")
    parser.add_argument("--device-root", type=Path, default=REPO_ROOT / "devices" / "local-sim")
    parser.add_argument("--project-root", type=Path, help="Project workspace (defaults to projects/PICU_A100)")
    parser.add_argument("--runtime-root", type=Path, help="Explicit runtime source (overrides --project-root)")
    args = parser.parse_args()

    device_root = args.device_root if args.device_root.is_absolute() else REPO_ROOT / args.device_root
    runtime_src = resolve_runtime_root(args.project_root, args.runtime_root)
    device_root.mkdir(parents=True, exist_ok=True)
    target = device_root / "runtime"
    copy_runtime(runtime_src, target)
    print("Run the simulator via:")
    print(f"  python {target / 'simulate_logging.py'} --device-root {device_root}")


if __name__ == "__main__":
    main()
