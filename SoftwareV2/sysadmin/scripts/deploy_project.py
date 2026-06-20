#!/usr/bin/env python3
"""Build artefacts and deploy them into the firmware sandbox."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

SYSADMIN_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = SYSADMIN_ROOT.parent
PROJECTS_DIR = REPO_ROOT / "projects"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config_loader import get_default_project_info, load_project_config  # type: ignore

DEFAULT_PROJECT_NAME, DEFAULT_PROJECT_ROOT = get_default_project_info()
DEFAULT_DEVICE_ROOT = Path(load_project_config(DEFAULT_PROJECT_ROOT)["project"]["device_root"])

BUILD_COMMANDS = [
    ["python", "scripts/export_module_params.py", "--module", "modules.windows_system", "--output", "params/pi_params.toml"],
    ["python", "scripts/merge_params.py"],
    ["python", "scripts/gen_config.py"],
    ["python", "scripts/gen_log_layout.py"],
]


def run_build() -> None:
    for cmd in BUILD_COMMANDS:
        print("->", " ".join(cmd))
        subprocess.check_call(cmd, cwd=SYSADMIN_ROOT)


def copy_artifacts(project_name: str, destination: Path, project_root: Path) -> dict:
    source = SYSADMIN_ROOT / "build"
    active_dir = destination / "artefacts" / "active"
    active_dir.mkdir(parents=True, exist_ok=True)
    artifacts = {}
    for filename in ("parameters.toml", "config.toml", "log_layout.toml"):
        src = source / filename
        if not src.exists():
            raise SystemExit(f"Missing artifact: {src}")
        dst = active_dir / filename
        shutil.copy2(src, dst)
        artifacts[filename] = str(dst)
    synthetic_src = project_root / "artefacts" / "synthetic_signals.toml"
    if synthetic_src.exists():
        dst = active_dir / "synthetic_signals.toml"
        shutil.copy2(synthetic_src, dst)
        artifacts["synthetic_signals.toml"] = str(dst)
    stm_io_src = project_root / "artefacts" / "stm_io_config.toml"
    if stm_io_src.exists():
        dst = active_dir / "stm_io_config.toml"
        shutil.copy2(stm_io_src, dst)
        artifacts["stm_io_config.toml"] = str(dst)
    metadata = {
        "project": project_name,
        "artifacts": artifacts,
        "timestamp": datetime.utcnow().isoformat() + "Z",
    }
    return metadata


def write_device_info(project_name: str, artifacts_meta: dict, device_name: str, device_id: str, device_root: Path) -> None:
    state_dir = device_root / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    params_path = Path(artifacts_meta["artifacts"]["parameters.toml"])
    parameters_hash = hashlib.sha256(params_path.read_bytes()).hexdigest()
    info = {
        "device_id": device_id,
        "device_name": device_name,
        "project": project_name,
        "last_deploy": artifacts_meta["timestamp"],
        "parameters_hash": parameters_hash,
        "active_artifacts": artifacts_meta["artifacts"],
        "slots": [
            {"id": 0, "mode": "rw", "occupied": False},
        ] + [
            {"id": idx, "mode": "ro", "occupied": False} for idx in range(1, 8)
        ],
    }
    (state_dir / "device_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"Updated device info at {state_dir / 'device_info.json'}")


def resolve_project_root(project_name: str, explicit_root: Optional[Path]) -> Path:
    if explicit_root:
        return explicit_root if explicit_root.is_absolute() else REPO_ROOT / explicit_root
    target = project_name or DEFAULT_PROJECT_NAME
    if target == DEFAULT_PROJECT_NAME:
        return DEFAULT_PROJECT_ROOT
    return PROJECTS_DIR / target


def sync_runtime(device_root: Path, runtime_src: Path) -> None:
    runtime_dst = device_root / "runtime"
    if not runtime_src.exists():
        raise SystemExit(f"Runtime source not found: {runtime_src}")
    if runtime_dst.exists():
        shutil.rmtree(runtime_dst)
    shutil.copytree(runtime_src, runtime_dst)
    print(f"Copied runtime -> {runtime_dst}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build and deploy artefacts to a device sandbox")
    parser.add_argument("--project", default=DEFAULT_PROJECT_NAME, help="Project name to record in device info")
    parser.add_argument("--project-root", type=Path, help="Override project root (defaults to projects/<project>)")
    parser.add_argument("--device-name", default="LocalRasPiSim")
    parser.add_argument("--device-id", default="local-sim")
    parser.add_argument("--device-root", type=Path, default=DEFAULT_DEVICE_ROOT)
    parser.add_argument("--skip-build", action="store_true", help="Skip rebuilding artefacts before deploy")
    parser.add_argument("--skip-runtime", action="store_true", help="Skip copying the project runtime to the device")
    args = parser.parse_args()

    device_root = args.device_root if args.device_root.is_absolute() else REPO_ROOT / args.device_root
    device_root.mkdir(parents=True, exist_ok=True)
    project_root = resolve_project_root(args.project, args.project_root)
    runtime_src = project_root / "firmware" / "runtime"
    if not args.skip_build:
        run_build()
    metadata = copy_artifacts(args.project, device_root, project_root)
    write_device_info(args.project, metadata, args.device_name, args.device_id, device_root)
    if not args.skip_runtime:
        sync_runtime(device_root, runtime_src)
    print(f"Deployed project '{args.project}' to {device_root / 'artefacts' / 'active'}")


if __name__ == "__main__":
    main()
