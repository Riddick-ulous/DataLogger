from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_ROOT = REPO_ROOT / "sysadmin" / "scripts"
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.append(str(SCRIPTS_ROOT))

from can_dbc_import import DbcImportError, list_dbc_files, rebuild_can_artifacts_from_registry  # type: ignore


@dataclass
class BuildPushResult:
    ok: bool
    message: str
    pushed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


Runner = Callable[[list[str]], subprocess.CompletedProcess]


def build_and_push_project_artifacts(
    *,
    project_root: Path,
    device_alias: str,
    registry: Path,
    config_path: Optional[Path],
    log_layout_path: Optional[Path],
    python: str = sys.executable,
    repo_root: Path = REPO_ROOT,
    runner: Optional[Runner] = None,
) -> BuildPushResult:
    project_root = project_root.resolve()
    registry = registry.resolve()
    runner = runner or _run_command
    warnings: list[str] = []
    errors: list[str] = []
    pushed: list[str] = []
    routing_applied = False

    if not device_alias:
        return BuildPushResult(False, "Select/connect a device before pushing project artefacts.", errors=["missing device"])

    build_cmd = [
        python,
        str(repo_root / "sysadmin" / "scripts" / "build_artifacts.py"),
        "--project-root",
        str(project_root),
    ]
    build_result = runner(build_cmd)
    if build_result.returncode != 0:
        return BuildPushResult(False, _last_output(build_result) or "Build artefacts failed.", errors=[_last_output(build_result)])

    dbc_state = list_dbc_files(project_root)
    if dbc_state.get("registry_exists"):
        try:
            rebuild = rebuild_can_artifacts_from_registry(project_root)
            warnings.extend(str(item) for item in rebuild.get("warnings", []) or [])
        except DbcImportError as exc:
            return BuildPushResult(False, f"CAN rebuild failed: {exc}", errors=[str(exc)])
    elif dbc_state.get("legacy_can_artifacts"):
        warnings.append("CAN rebuild skipped: no dbc_registry.toml. Re-import source DBC to enable rebuild.")
    else:
        warnings.append("CAN rebuild skipped: no DBC registry yet.")

    for source, remote in _project_artifact_files(project_root, config_path, log_layout_path):
        if not source.exists():
            warnings.append(f"Skipped missing artefact: {source}")
            continue
        cmd = [
            python,
            str(repo_root / "sysadmin" / "scripts" / "push_via_network.py"),
            "--device",
            device_alias,
            "--registry",
            str(registry),
            "--target",
            "artefact",
            "--file",
            str(source),
            "--remote-name",
            remote,
        ]
        result = runner(cmd)
        if result.returncode != 0:
            errors.append(_last_output(result) or f"Push failed: {remote}")
            continue
        pushed.append(remote)

    if errors:
        return BuildPushResult(False, f"Build succeeded, but {len(errors)} artefact push(es) failed.", pushed=pushed, warnings=warnings, errors=errors)
    if "can_routing_config.toml" in pushed:
        apply_cmd = [
            python,
            str(repo_root / "sysadmin" / "scripts" / "device_control.py"),
            "can_apply_routing",
            "--device",
            device_alias,
            "--registry",
            str(registry),
        ]
        apply_result = runner(apply_cmd)
        if apply_result.returncode == 0:
            routing_applied = True
        else:
            warnings.append(
                "CAN routing apply skipped/failed after push: "
                f"{_last_output(apply_result) or 'runtime not reachable; routing will apply on next runtime start'}"
            )
    suffix = " CAN routing applied." if routing_applied else ""
    return BuildPushResult(True, f"Build & push complete ({len(pushed)} artefact files).{suffix}", pushed=pushed, warnings=warnings)


def _project_artifact_files(project_root: Path, config_path: Optional[Path], log_layout_path: Optional[Path]) -> list[tuple[Path, str]]:
    artefacts = project_root / "artefacts"
    files: list[tuple[Path, str]] = []
    if config_path is not None:
        files.append((config_path, "config.toml"))
    files.extend(
        [
            (artefacts / "dbc_registry.toml", "dbc_registry.toml"),
            (artefacts / "can_signal_catalog.toml", "can_signal_catalog.toml"),
            (artefacts / "can_config.toml", "can_config.toml"),
            (artefacts / "can_routing_config.toml", "can_routing_config.toml"),
            (artefacts / "live_layout.toml", "live_layout.toml"),
        ]
    )
    dbc_dir = artefacts / "dbc"
    if dbc_dir.exists():
        for dbc_path in sorted(dbc_dir.glob("*.dbc")):
            files.append((dbc_path, f"dbc/{dbc_path.name}"))
    if log_layout_path is not None:
        files.append((log_layout_path, "log_layout.toml"))
    return files


def _run_command(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def _last_output(result: subprocess.CompletedProcess) -> str:
    output = (result.stdout or "").strip() or (result.stderr or "").strip()
    return output.splitlines()[-1] if output else ""
