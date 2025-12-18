#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
PROJECTS_DIR = REPO_ROOT / "projects"
DEFAULT_CONFIG = REPO_ROOT / "sysadmin" / "build" / "config.toml"
DEFAULT_LAYOUT = REPO_ROOT / "sysadmin" / "build" / "log_layout.toml"
DEFAULT_TEMPLATE_PROJECT = "PICU_A100"


def copy_directory(src: Path, dst: Path, include_user_modules: bool) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    if include_user_modules:
        shutil.copytree(src, dst)
    else:
        shutil.copytree(
            src,
            dst,
            ignore=shutil.ignore_patterns("modules/*.py", "modules/*.pyc", "modules/__pycache__"),
        )


def write_project_manifest(name: str, description: str, include_user_modules: bool, target_dir: Path) -> None:
    manifest = {
        "name": name,
        "description": description,
        "firmware_path": "firmware/runtime",
        "include_user_modules": include_user_modules,
        "created": datetime.now(timezone.utc).isoformat(),
        "source": "bootstrap",
        "configs": [
            {"label": "default", "path": "artefacts/configs/default.toml"},
        ],
        "log_layouts": [
            {"label": "default", "path": "artefacts/log_layouts/default.toml"},
        ],
    }
    out_path = target_dir / "project.json"
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def resolve_template_runtime(template_runtime: Path | None, template_project: str | None) -> Path:
    if template_runtime:
        return template_runtime if template_runtime.is_absolute() else REPO_ROOT / template_runtime
    project_name = template_project or DEFAULT_TEMPLATE_PROJECT
    template_root = PROJECTS_DIR / project_name
    return template_root / "firmware" / "runtime"


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a new SysAdmin project workspace")
    parser.add_argument("name", help="Project name (e.g. PICU_A100)")
    parser.add_argument("--description", default="New project")
    parser.add_argument("--include-user-modules", action="store_true", help="Copy user modules into the new project")
    parser.add_argument("--use-default-configs", action="store_true", help="Seed config/log layout from sysadmin/build")
    parser.add_argument("--template-project", default=DEFAULT_TEMPLATE_PROJECT, help="Existing project to clone the runtime from")
    parser.add_argument("--template-runtime", type=Path, help="Explicit runtime path (overrides --template-project)")
    args = parser.parse_args()

    project_dir = PROJECTS_DIR / args.name
    (project_dir / "artefacts" / "configs").mkdir(parents=True, exist_ok=True)
    (project_dir / "artefacts" / "log_layouts").mkdir(parents=True, exist_ok=True)
    (project_dir / "firmware").mkdir(parents=True, exist_ok=True)

    if args.use_default_configs:
        if DEFAULT_CONFIG.exists():
            shutil.copy2(DEFAULT_CONFIG, project_dir / "artefacts" / "configs" / "default.toml")
        if DEFAULT_LAYOUT.exists():
            shutil.copy2(DEFAULT_LAYOUT, project_dir / "artefacts" / "log_layouts" / "default.toml")

    template_runtime = resolve_template_runtime(args.template_runtime, args.template_project)
    if not template_runtime.exists():
        raise SystemExit(f"Template runtime not found: {template_runtime}")
    copy_directory(template_runtime, project_dir / "firmware" / "runtime", args.include_user_modules)
    write_project_manifest(args.name, args.description, args.include_user_modules, project_dir)
    print(f"[sysadmin] Created project at {project_dir}")


if __name__ == "__main__":
    main()
