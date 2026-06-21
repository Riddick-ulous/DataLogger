from __future__ import annotations

import contextlib
import io
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from sysadmin.core.channel_catalog import Channel, ChannelCatalog, load_channel_catalog
from sysadmin.core.live_layout import (
    LiveLayout,
    LayoutWidget,
    add_widget,
    load_layout,
    move_widget,
    save_layout,
    update_widget_properties,
    update_widget_type,
    validate_layout,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_ROOT = REPO_ROOT / "sysadmin" / "scripts"
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.append(str(SCRIPTS_ROOT))

from can_dbc_import import (  # type: ignore
    DbcImportError,
    import_dbc_into_project,
    list_dbc_files,
    rebuild_can_artifacts_from_registry,
    remove_dbc_from_project,
    set_dbc_enabled,
)
from push_artifacts import push_project_artifacts  # type: ignore


@dataclass
class WorkspaceActionResult:
    ok: bool
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass
class WorkspaceArtifactStatus:
    name: str
    path: Path
    exists: bool
    required: bool = True
    note: str = ""


class DbcCanWorkspaceController:
    def __init__(
        self,
        project_root: Path,
        *,
        device_root: Optional[Path] = None,
        push_func: Optional[Callable[[Path, Path], Any]] = None,
    ):
        self.project_root = project_root.resolve()
        self.device_root = device_root.resolve() if device_root else None
        self.push_func = push_func
        self.last_result = WorkspaceActionResult(True, "ready")
        self.catalog: ChannelCatalog = load_channel_catalog(self.project_root)
        self.layout: LiveLayout = load_layout(self.project_root)

    def refresh(self) -> None:
        self.catalog = load_channel_catalog(self.project_root)
        self.layout = load_layout(self.project_root)

    def list_dbcs(self) -> dict[str, Any]:
        return list_dbc_files(self.project_root)

    def import_dbc(self, dbc_path: Path, local_node: str, dbc_id: Optional[str] = None) -> WorkspaceActionResult:
        if not dbc_path:
            return self._fail("Select a .dbc file first.")
        if not str(dbc_path).lower().endswith(".dbc"):
            return self._fail(f"Selected file is not a .dbc: {dbc_path}")
        if not local_node.strip():
            return self._fail("local_node is required.")
        try:
            result = import_dbc_into_project(self.project_root, dbc_path, local_node.strip(), dbc_id=dbc_id or None)
            self.refresh()
            return self._ok(
                f"Imported DBC '{result.get('dbc_id')}' with {result.get('messages_total', 0)} messages.",
                result,
            )
        except DbcImportError as exc:
            return self._fail(str(exc))

    def rebuild_can_artifacts(self) -> WorkspaceActionResult:
        try:
            result = rebuild_can_artifacts_from_registry(self.project_root)
            self.refresh()
            return self._ok(
                f"Rebuilt CAN artefacts from {result.get('enabled_dbc_files', 0)} enabled DBC(s).",
                result,
            )
        except DbcImportError as exc:
            return self._fail(str(exc))

    def set_dbc_enabled(self, dbc_id: str, enabled: bool) -> WorkspaceActionResult:
        if not dbc_id:
            return self._fail("Select a DBC registry entry first.")
        try:
            result = set_dbc_enabled(self.project_root, dbc_id, enabled)
            self.refresh()
            state = "enabled" if enabled else "disabled"
            return self._ok(f"DBC '{dbc_id}' {state}.", result)
        except DbcImportError as exc:
            return self._fail(str(exc))

    def remove_dbc(self, dbc_id: str, *, delete_file: bool = False) -> WorkspaceActionResult:
        if not dbc_id:
            return self._fail("Select a DBC registry entry first.")
        try:
            result = remove_dbc_from_project(self.project_root, dbc_id, delete_file=delete_file)
            self.refresh()
            return self._ok(f"DBC '{dbc_id}' removed.", result)
        except DbcImportError as exc:
            return self._fail(str(exc))

    def channels(
        self,
        *,
        search: str = "",
        can: bool = False,
        can_rx: bool = False,
        can_tx: bool = False,
        writable: bool = False,
        stm: bool = False,
        runtime: bool = False,
        raspi: bool = False,
    ) -> list[Channel]:
        channels = self.catalog.filter(
            search=search or None,
            category="CAN" if can else None,
            rx=can_rx,
            tx=can_tx,
            writable=writable,
        )
        if stm:
            channels = [channel for channel in channels if channel.source.startswith("stm32")]
        if runtime:
            channels = [channel for channel in channels if channel.source == "runtime_control"]
        if raspi:
            channels = [channel for channel in channels if channel.source == "raspi_system"]
        return channels

    def add_channel_to_layout(self, channel_id: str, widget_type: Optional[str] = None) -> WorkspaceActionResult:
        channel = self.catalog.by_id().get(channel_id)
        if channel is None:
            return self._fail(f"Unknown channel: {channel_id}")
        selected_type = widget_type or channel.default_widget_type
        if selected_type == "control" and not channel.writable:
            return self._fail("Control widgets require a writable channel.")
        if selected_type not in channel.allowed_widget_types:
            selected_type = channel.default_widget_type
        widget = add_widget(
            self.layout,
            channel.channel_id,
            selected_type,
            title=channel.display_name,
            unit=channel.unit,
        )
        save_layout(self.project_root, self.layout)
        return self._ok(f"Added {channel.display_name} as {selected_type}.", {"widget": widget.to_dict()})

    def update_layout_widget(
        self,
        widget_id: str,
        *,
        widget_type: str,
        title: str = "",
        unit: str = "",
        x: int = 0,
        y: int = 0,
        w: int = 2,
        h: int = 1,
    ) -> WorkspaceActionResult:
        widget = self._find_widget(widget_id)
        if widget is None:
            return self._fail(f"Widget not found: {widget_id}")
        channel = self.catalog.by_id().get(widget.channel_id)
        if widget_type == "control" and channel is not None and not channel.writable:
            return self._fail("Control widgets require a writable channel.")
        update_widget_type(self.layout, widget_id, widget_type)
        update_widget_properties(self.layout, widget_id, title=title, unit=unit)
        move_widget(self.layout, widget_id, x, y, w, h)
        save_layout(self.project_root, self.layout)
        return self._ok(f"Updated widget '{widget_id}'.", {"widget": self._find_widget(widget_id).to_dict()})

    def save_live_layout(self) -> WorkspaceActionResult:
        path = save_layout(self.project_root, self.layout)
        validation = validate_layout(self.layout, self.catalog)
        details = {"path": str(path), "validation": validation}
        warnings = validation["errors"] + validation["warnings"]
        message = f"Saved live layout: {path}"
        return self._ok(message, details, warnings=warnings)

    def validate_live_layout(self) -> dict[str, list[str]]:
        return validate_layout(self.layout, self.catalog)

    def artifact_status(self) -> dict[str, Any]:
        artefacts = self.project_root / "artefacts"
        registry = self.list_dbcs()
        statuses = [
            WorkspaceArtifactStatus("dbc_registry.toml", artefacts / "dbc_registry.toml", (artefacts / "dbc_registry.toml").exists(), required=False),
            WorkspaceArtifactStatus("dbc/*.dbc", artefacts / "dbc", (artefacts / "dbc").exists() and any((artefacts / "dbc").glob("*.dbc")), required=False),
            WorkspaceArtifactStatus("can_signal_catalog.toml", artefacts / "can_signal_catalog.toml", (artefacts / "can_signal_catalog.toml").exists()),
            WorkspaceArtifactStatus("can_config.toml", artefacts / "can_config.toml", (artefacts / "can_config.toml").exists()),
            WorkspaceArtifactStatus("can_routing_config.toml", artefacts / "can_routing_config.toml", (artefacts / "can_routing_config.toml").exists()),
            WorkspaceArtifactStatus("live_layout.toml", artefacts / "live_layout.toml", (artefacts / "live_layout.toml").exists()),
        ]
        missing_required = [item.name for item in statuses if item.required and not item.exists]
        legacy = bool(registry.get("legacy_can_artifacts"))
        warnings = list(self.catalog.warnings)
        if legacy:
            warnings.append("Legacy CAN artefacts exist without dbc_registry.toml. Re-import the source DBC before rebuild.")
        return {
            "project_root": str(self.project_root),
            "registry_exists": bool(registry.get("registry_exists")),
            "legacy_can_artifacts": legacy,
            "legacy_message_count": int(registry.get("legacy_message_count", 0) or 0),
            "dbc_count": len(registry.get("dbc_files") or []),
            "rebuild_possible": bool(registry.get("registry_exists")) or not legacy,
            "missing_required": missing_required,
            "warnings": warnings,
            "files": statuses,
        }

    def push_artifacts(self, device_root: Optional[Path] = None) -> WorkspaceActionResult:
        target = (device_root or self.device_root)
        if target is None:
            return self._fail("Device root is required for local artefact push.")
        try:
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                if self.push_func:
                    self.push_func(target, self.project_root)
                else:
                    push_project_artifacts(target, self.project_root)
            output = buffer.getvalue().strip()
            details = {"device_root": str(target), "output": output}
            return self._ok(f"Pushed DBC/CAN/live artefacts to {target}.", details)
        except Exception as exc:
            return self._fail(str(exc))

    def _find_widget(self, widget_id: str) -> Optional[LayoutWidget]:
        for widget in self.layout.widgets:
            if widget.id == widget_id:
                return widget
        return None

    def _ok(self, message: str, details: Optional[dict[str, Any]] = None, *, warnings: Optional[list[str]] = None) -> WorkspaceActionResult:
        result_warnings = list(warnings or [])
        if details:
            result_warnings.extend(str(item) for item in details.get("warnings", []) or [])
        self.last_result = WorkspaceActionResult(True, message, details or {}, result_warnings)
        return self.last_result

    def _fail(self, message: str) -> WorkspaceActionResult:
        self.last_result = WorkspaceActionResult(False, message)
        return self.last_result

