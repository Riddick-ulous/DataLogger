from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

try:  # pragma: no cover - PySide6 might be missing on CI
    from PySide6 import QtCore, QtWidgets
except ImportError:  # pragma: no cover - CLI help remains available
    QtCore = QtWidgets = None

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sysadmin.core.channel_catalog import Channel
from sysadmin.core.dbc_can_workspace import DbcCanWorkspaceController, WorkspaceActionResult


def _suggest_dbc_id(path: Path) -> str:
    return "".join(char if char.isalnum() or char in {"_", "-"} else "_" for char in path.stem).strip("_") or "dbc"


if QtWidgets is not None:

    class DbcImportDialog(QtWidgets.QDialog):  # type: ignore[misc]
        def __init__(self, controller: DbcCanWorkspaceController, parent=None):
            super().__init__(parent)
            self.controller = controller
            self.setWindowTitle("Import DBC")
            self.resize(640, 360)
            layout = QtWidgets.QVBoxLayout()
            self.setLayout(layout)
            form = QtWidgets.QFormLayout()
            file_row = QtWidgets.QHBoxLayout()
            self.file_edit = QtWidgets.QLineEdit()
            self.file_edit.textChanged.connect(self._suggest_id_from_file)
            browse = QtWidgets.QPushButton("Browse")
            browse.clicked.connect(self._browse)
            file_row.addWidget(self.file_edit)
            file_row.addWidget(browse)
            self.local_node_edit = QtWidgets.QLineEdit()
            self.id_edit = QtWidgets.QLineEdit()
            form.addRow("DBC file", file_row)
            form.addRow("local_node", self.local_node_edit)
            form.addRow("id", self.id_edit)
            layout.addLayout(form)
            button_row = QtWidgets.QHBoxLayout()
            import_button = QtWidgets.QPushButton("Import")
            close_button = QtWidgets.QPushButton("Close")
            import_button.clicked.connect(self._import)
            close_button.clicked.connect(self.close)
            button_row.addWidget(import_button)
            button_row.addStretch()
            button_row.addWidget(close_button)
            layout.addLayout(button_row)
            self.result_text = QtWidgets.QTextEdit()
            self.result_text.setReadOnly(True)
            layout.addWidget(self.result_text)

        def _browse(self) -> None:
            path, _filter = QtWidgets.QFileDialog.getOpenFileName(self, "Select DBC", str(self.controller.project_root), "DBC files (*.dbc);;All files (*)")
            if path:
                self.file_edit.setText(path)

        def _suggest_id_from_file(self, text: str) -> None:
            if text and not self.id_edit.text().strip():
                self.id_edit.setText(_suggest_dbc_id(Path(text)))

        def _import(self) -> None:
            result = self.controller.import_dbc(
                Path(self.file_edit.text().strip()),
                self.local_node_edit.text(),
                self.id_edit.text().strip() or None,
            )
            self.result_text.setPlainText(_format_result(result))
            if isinstance(self.parent(), DbcCanWorkspaceWindow):
                self.parent().refresh_all()


    class DbcCanWorkspaceWindow(QtWidgets.QMainWindow):  # type: ignore[misc]
        def __init__(
            self,
            controller: DbcCanWorkspaceController,
            *,
            device: str = "",
            registry: Optional[Path] = None,
            initial_tab: str = "dbcs",
            initial_filter: str = "",
            show_import_dialog: bool = False,
        ):
            super().__init__()
            self.controller = controller
            self.device = device
            self.registry = registry
            self._channel_map: dict[int, str] = {}
            self._dbc_map: dict[int, str] = {}
            self.setWindowTitle("Experimental DBC / CAN Workspace")
            self.resize(1180, 760)
            self.status = QtWidgets.QStatusBar()
            self.setStatusBar(self.status)
            self.tabs = QtWidgets.QTabWidget()
            self.setCentralWidget(self.tabs)
            self._create_dbcs_tab()
            self._create_channels_tab(initial_filter)
            self._create_artefacts_tab()
            self._create_runtime_tab()
            self.refresh_all()
            tab_map = {"dbcs": 0, "channels": 1, "artefacts": 2, "runtime": 3}
            self.tabs.setCurrentIndex(tab_map.get(initial_tab, 0))
            if show_import_dialog:
                QtCore.QTimer.singleShot(0, self.open_import_dialog)

        def _create_dbcs_tab(self) -> None:
            tab = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout()
            tab.setLayout(layout)
            self.dbc_warning_label = QtWidgets.QLabel("")
            self.dbc_warning_label.setWordWrap(True)
            self.dbc_table = QtWidgets.QTableWidget(0, 7)
            self.dbc_table.setHorizontalHeaderLabels(["id", "enabled", "path", "local_node", "messages", "signals", "warnings"])
            self.dbc_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
            self.dbc_table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
            self.dbc_table.horizontalHeader().setStretchLastSection(True)
            buttons = QtWidgets.QHBoxLayout()
            import_button = QtWidgets.QPushButton("Import DBC")
            enable_button = QtWidgets.QPushButton("Enable")
            disable_button = QtWidgets.QPushButton("Disable")
            remove_button = QtWidgets.QPushButton("Remove")
            rebuild_button = QtWidgets.QPushButton("Rebuild")
            refresh_button = QtWidgets.QPushButton("Refresh")
            import_button.clicked.connect(self.open_import_dialog)
            enable_button.clicked.connect(lambda: self._run_dbc_action("enable"))
            disable_button.clicked.connect(lambda: self._run_dbc_action("disable"))
            remove_button.clicked.connect(lambda: self._run_dbc_action("remove"))
            rebuild_button.clicked.connect(lambda: self._set_result(self.controller.rebuild_can_artifacts(), refresh=True))
            refresh_button.clicked.connect(self.refresh_all)
            for button in (import_button, enable_button, disable_button, remove_button, rebuild_button, refresh_button):
                buttons.addWidget(button)
            buttons.addStretch()
            self.dbc_result_text = QtWidgets.QTextEdit()
            self.dbc_result_text.setReadOnly(True)
            self.dbc_result_text.setFixedHeight(140)
            layout.addWidget(self.dbc_warning_label)
            layout.addWidget(self.dbc_table)
            layout.addLayout(buttons)
            layout.addWidget(self.dbc_result_text)
            self.tabs.addTab(tab, "DBCs")

        def _create_channels_tab(self, initial_filter: str) -> None:
            tab = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout()
            tab.setLayout(layout)
            filter_row = QtWidgets.QHBoxLayout()
            self.channel_search = QtWidgets.QLineEdit()
            self.channel_search.setPlaceholderText("Search")
            self.channel_search.textChanged.connect(self.refresh_channels)
            self.filter_can = QtWidgets.QCheckBox("CAN")
            self.filter_can_rx = QtWidgets.QCheckBox("CAN RX")
            self.filter_can_tx = QtWidgets.QCheckBox("CAN TX")
            self.filter_writable = QtWidgets.QCheckBox("writable")
            self.filter_stm = QtWidgets.QCheckBox("STM")
            self.filter_runtime = QtWidgets.QCheckBox("Runtime")
            self.filter_raspi = QtWidgets.QCheckBox("Raspberry/System")
            for box in (self.filter_can, self.filter_can_rx, self.filter_can_tx, self.filter_writable, self.filter_stm, self.filter_runtime, self.filter_raspi):
                box.stateChanged.connect(self.refresh_channels)
                filter_row.addWidget(box)
            filter_row.insertWidget(0, self.channel_search)
            self.channel_table = QtWidgets.QTableWidget(0, 10)
            self.channel_table.setHorizontalHeaderLabels(
                ["channel_id", "display_name", "category", "source", "unit", "readable", "writable", "tx_enabled", "default_widget_type", "warnings"]
            )
            self.channel_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
            self.channel_table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
            self.channel_table.horizontalHeader().setStretchLastSection(True)
            buttons = QtWidgets.QHBoxLayout()
            add_default = QtWidgets.QPushButton("Add to Live Layout")
            add_numeric = QtWidgets.QPushButton("Add as Numeric")
            add_graph = QtWidgets.QPushButton("Add as Graph")
            add_gauge = QtWidgets.QPushButton("Add as Gauge")
            add_control = QtWidgets.QPushButton("Add as Control")
            open_live = QtWidgets.QPushButton("Open Live GUI")
            add_default.clicked.connect(lambda: self._add_selected_channel(None))
            add_numeric.clicked.connect(lambda: self._add_selected_channel("numeric"))
            add_graph.clicked.connect(lambda: self._add_selected_channel("graph"))
            add_gauge.clicked.connect(lambda: self._add_selected_channel("gauge"))
            add_control.clicked.connect(lambda: self._add_selected_channel("control"))
            open_live.clicked.connect(self._open_live_gui)
            for button in (add_default, add_numeric, add_graph, add_gauge, add_control, open_live):
                buttons.addWidget(button)
            buttons.addStretch()
            self.channel_result_text = QtWidgets.QTextEdit()
            self.channel_result_text.setReadOnly(True)
            self.channel_result_text.setFixedHeight(110)
            layout.addLayout(filter_row)
            layout.addWidget(self.channel_table)
            layout.addLayout(buttons)
            layout.addWidget(self.channel_result_text)
            self.tabs.addTab(tab, "Channels")
            if initial_filter.lower() == "can":
                self.filter_can.setChecked(True)

        def _create_artefacts_tab(self) -> None:
            tab = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout()
            tab.setLayout(layout)
            self.artifact_summary_label = QtWidgets.QLabel("")
            self.artifact_summary_label.setWordWrap(True)
            self.artifact_table = QtWidgets.QTableWidget(0, 4)
            self.artifact_table.setHorizontalHeaderLabels(["artefact", "exists", "required", "path"])
            self.artifact_table.horizontalHeader().setStretchLastSection(True)
            device_row = QtWidgets.QHBoxLayout()
            self.device_root_edit = QtWidgets.QLineEdit(str(self.controller.device_root or ""))
            browse_device = QtWidgets.QPushButton("Browse")
            browse_device.clicked.connect(self._browse_device_root)
            device_row.addWidget(QtWidgets.QLabel("Device root"))
            device_row.addWidget(self.device_root_edit)
            device_row.addWidget(browse_device)
            buttons = QtWidgets.QHBoxLayout()
            rebuild_button = QtWidgets.QPushButton("Rebuild CAN Artefacts")
            push_button = QtWidgets.QPushButton("Push Artefacts")
            rebuild_button.clicked.connect(lambda: self._set_result(self.controller.rebuild_can_artifacts(), target="artefacts", refresh=True))
            push_button.clicked.connect(self._push_artifacts)
            buttons.addWidget(rebuild_button)
            buttons.addWidget(push_button)
            buttons.addStretch()
            advanced = QtWidgets.QGroupBox("Advanced / Debug")
            advanced_layout = QtWidgets.QHBoxLayout()
            advanced.setLayout(advanced_layout)
            push_can = QtWidgets.QPushButton("Push CAN/DBC only")
            push_live = QtWidgets.QPushButton("Push Live Layout only")
            push_can.clicked.connect(lambda: self._run_push_artifacts_cli("--can-all"))
            push_live.clicked.connect(lambda: self._run_push_artifacts_cli("--live-layout"))
            advanced_layout.addWidget(push_can)
            advanced_layout.addWidget(push_live)
            advanced_layout.addStretch()
            self.artifact_result_text = QtWidgets.QTextEdit()
            self.artifact_result_text.setReadOnly(True)
            self.artifact_result_text.setFixedHeight(150)
            layout.addWidget(self.artifact_summary_label)
            layout.addWidget(self.artifact_table)
            layout.addLayout(device_row)
            layout.addLayout(buttons)
            layout.addWidget(advanced)
            layout.addWidget(self.artifact_result_text)
            self.tabs.addTab(tab, "Artefacts / Deploy")

        def _create_runtime_tab(self) -> None:
            tab = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout()
            tab.setLayout(layout)
            buttons = QtWidgets.QHBoxLayout()
            can_monitor = QtWidgets.QPushButton("Open CAN Monitor")
            tx_help = QtWidgets.QPushButton("TX Signal Help")
            rx_status = QtWidgets.QPushButton("RX Simulation Status")
            rx_step = QtWidgets.QPushButton("RX Simulation Step")
            can_monitor.clicked.connect(self._open_can_monitor)
            tx_help.clicked.connect(lambda: self._open_tool("device_control.py", ["--help"], "device_control help"))
            rx_status.clicked.connect(lambda: self._runtime_message("RX simulation status is configured through can_config.toml; no dedicated GUI status action is implemented yet."))
            rx_step.clicked.connect(lambda: self._runtime_message("RX simulation step remains a runtime/test helper. No GUI step action is implemented yet."))
            for button in (can_monitor, tx_help, rx_status, rx_step):
                buttons.addWidget(button)
            buttons.addStretch()
            self.runtime_result_text = QtWidgets.QTextEdit()
            self.runtime_result_text.setReadOnly(True)
            layout.addLayout(buttons)
            layout.addWidget(self.runtime_result_text)
            self.tabs.addTab(tab, "Runtime / Debug")

        def refresh_all(self) -> None:
            self.controller.refresh()
            self.refresh_dbcs()
            self.refresh_channels()
            self.refresh_artifacts()

        def refresh_dbcs(self) -> None:
            data = self.controller.list_dbcs()
            self.dbc_table.setRowCount(0)
            self._dbc_map = {}
            entries = data.get("dbc_files") or []
            for row, entry in enumerate(entries):
                self.dbc_table.insertRow(row)
                dbc_id = str(entry.get("id", ""))
                self._dbc_map[row] = dbc_id
                values = [
                    dbc_id,
                    "yes" if entry.get("enabled", True) else "no",
                    str(entry.get("path", "")),
                    str(entry.get("local_node", "")),
                    str(entry.get("messages_total", 0)),
                    str(entry.get("signals_total", 0)),
                    "; ".join(str(item) for item in entry.get("warnings", []) or []),
                ]
                for col, value in enumerate(values):
                    self.dbc_table.setItem(row, col, QtWidgets.QTableWidgetItem(value))
            if data.get("legacy_can_artifacts"):
                self.dbc_warning_label.setText(
                    f"Legacy CAN artefacts detected ({data.get('legacy_message_count', 0)} messages) without dbc_registry.toml. Re-import the source DBC before rebuild."
                )
            elif not entries:
                self.dbc_warning_label.setText("No DBC registry entries found.")
            else:
                self.dbc_warning_label.setText(f"{len(entries)} DBC registry entr{'y' if len(entries) == 1 else 'ies'} loaded.")

        def refresh_channels(self) -> None:
            if not hasattr(self, "channel_table"):
                return
            channels = self.controller.channels(
                search=self.channel_search.text() if hasattr(self, "channel_search") else "",
                can=self.filter_can.isChecked(),
                can_rx=self.filter_can_rx.isChecked(),
                can_tx=self.filter_can_tx.isChecked(),
                writable=self.filter_writable.isChecked(),
                stm=self.filter_stm.isChecked(),
                runtime=self.filter_runtime.isChecked(),
                raspi=self.filter_raspi.isChecked(),
            )
            self.channel_table.setRowCount(0)
            self._channel_map = {}
            for row, channel in enumerate(channels):
                self.channel_table.insertRow(row)
                self._channel_map[row] = channel.channel_id
                values = [
                    channel.channel_id,
                    channel.display_name,
                    channel.category,
                    channel.source,
                    channel.unit,
                    "yes" if channel.readable else "no",
                    "yes" if channel.writable else "no",
                    "yes" if channel.tx_enabled else "no",
                    channel.default_widget_type,
                    "; ".join(channel.warnings),
                ]
                for col, value in enumerate(values):
                    self.channel_table.setItem(row, col, QtWidgets.QTableWidgetItem(value))

        def refresh_artifacts(self) -> None:
            status = self.controller.artifact_status()
            files = status["files"]
            self.artifact_table.setRowCount(0)
            for row, item in enumerate(files):
                self.artifact_table.insertRow(row)
                values = [item.name, "yes" if item.exists else "no", "yes" if item.required else "optional", str(item.path)]
                for col, value in enumerate(values):
                    self.artifact_table.setItem(row, col, QtWidgets.QTableWidgetItem(value))
            summary = [
                f"Project: {status['project_root']}",
                f"DBCs: {status['dbc_count']}",
                f"Rebuild possible: {'yes' if status['rebuild_possible'] else 'no'}",
            ]
            if status["missing_required"]:
                summary.append("Missing: " + ", ".join(status["missing_required"]))
            if status["warnings"]:
                summary.append("Warnings: " + " | ".join(status["warnings"]))
            self.artifact_summary_label.setText("\n".join(summary))

        def open_import_dialog(self) -> None:
            dialog = DbcImportDialog(self.controller, self)
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()
            self._import_dialog = dialog

        def _selected_dbc_id(self) -> str:
            row = self.dbc_table.currentRow()
            return self._dbc_map.get(row, "")

        def _selected_channel_id(self) -> str:
            row = self.channel_table.currentRow()
            return self._channel_map.get(row, "")

        def _run_dbc_action(self, action: str) -> None:
            dbc_id = self._selected_dbc_id()
            if action == "enable":
                result = self.controller.set_dbc_enabled(dbc_id, True)
            elif action == "disable":
                result = self.controller.set_dbc_enabled(dbc_id, False)
            else:
                result = self.controller.remove_dbc(dbc_id)
            self._set_result(result, refresh=True)

        def _add_selected_channel(self, widget_type: Optional[str]) -> None:
            result = self.controller.add_channel_to_layout(self._selected_channel_id(), widget_type)
            self._set_result(result, target="channels", refresh=True)

        def _push_artifacts(self) -> None:
            device_root = Path(self.device_root_edit.text().strip()) if self.device_root_edit.text().strip() else None
            result = self.controller.push_artifacts(device_root)
            self._set_result(result, target="artefacts", refresh=True)

        def _browse_device_root(self) -> None:
            path = QtWidgets.QFileDialog.getExistingDirectory(self, "Select device root", self.device_root_edit.text() or str(REPO_ROOT))
            if path:
                self.device_root_edit.setText(path)

        def _run_push_artifacts_cli(self, flag: str) -> None:
            device_root = self.device_root_edit.text().strip()
            if not device_root:
                self._set_plain_result("Device root is required for local artefact push.", target="artefacts", error=True)
                return
            cmd = [
                sys.executable,
                str(REPO_ROOT / "sysadmin" / "scripts" / "push_artifacts.py"),
                "--device-root",
                device_root,
                "--project-root",
                str(self.controller.project_root),
                flag,
            ]
            self._run_visible_command(cmd, "artefacts")

        def _open_live_gui(self) -> None:
            cmd = [sys.executable, str(REPO_ROOT / "sysadmin" / "live" / "live_gui.py"), "--project-root", str(self.controller.project_root)]
            if self.device:
                cmd.extend(["--device", self.device])
            if self.registry:
                cmd.extend(["--registry", str(self.registry)])
            self._start_detached(cmd, "Live GUI")

        def _open_can_monitor(self) -> None:
            args = []
            if self.device:
                args.extend(["--device", self.device])
            if self.registry:
                args.extend(["--registry", str(self.registry)])
            self._open_tool("can_monitor.py", args, "CAN Monitor")

        def _open_tool(self, script_name: str, args: list[str], label: str) -> None:
            cmd = [sys.executable, str(REPO_ROOT / "sysadmin" / "scripts" / script_name), *args]
            self._start_detached(cmd, label)

        def _start_detached(self, cmd: list[str], label: str) -> None:
            try:
                creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) if os.name == "nt" else 0
                subprocess.Popen(cmd, creationflags=creationflags)
                self._runtime_message(f"Started {label}: {' '.join(cmd)}")
            except Exception as exc:
                self._runtime_message(f"Failed to start {label}: {exc}", error=True)

        def _run_visible_command(self, cmd: list[str], target: str) -> None:
            try:
                result = subprocess.run(cmd, capture_output=True, text=True)
                output = result.stdout.strip() or result.stderr.strip() or f"Command exited with {result.returncode}"
                self._set_plain_result(output, target=target, error=result.returncode != 0)
            except Exception as exc:
                self._set_plain_result(str(exc), target=target, error=True)

        def _runtime_message(self, message: str, *, error: bool = False) -> None:
            self._set_plain_result(message, target="runtime", error=error)

        def _set_result(self, result: WorkspaceActionResult, *, target: str = "dbcs", refresh: bool = False) -> None:
            self._set_plain_result(_format_result(result), target=target, error=not result.ok)
            if refresh:
                self.refresh_all()

        def _set_plain_result(self, text: str, *, target: str, error: bool = False) -> None:
            widget = {
                "dbcs": self.dbc_result_text,
                "channels": self.channel_result_text,
                "artefacts": self.artifact_result_text,
                "runtime": self.runtime_result_text,
            }.get(target, self.dbc_result_text)
            widget.setPlainText(text)
            self.status.showMessage(("Error: " if error else "") + text.splitlines()[0])


def _format_result(result: WorkspaceActionResult) -> str:
    payload = {
        "ok": result.ok,
        "message": result.message,
        "warnings": result.warnings,
        "details": result.details,
    }
    return json.dumps(payload, indent=2, default=str)


def main() -> None:
    parser = argparse.ArgumentParser(description="Open the experimental PySide DBC / CAN Workspace. Primary DBC workflow is the Textual DBC Manager.")
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--device-root", type=Path, help="Device sandbox root for local artefact push.")
    parser.add_argument("--device", default="", help="Device alias for runtime/debug tool launches.")
    parser.add_argument("--registry", type=Path, help="FindSys registry path for runtime/debug tool launches.")
    parser.add_argument("--tab", choices=["dbcs", "channels", "artefacts", "runtime"], default="dbcs")
    parser.add_argument("--channel-filter", choices=["", "can"], default="")
    parser.add_argument("--import-dialog", action="store_true", help="Open the DBC import dialog after startup.")
    args = parser.parse_args()

    if QtWidgets is None:  # pragma: no cover - environment dependent
        raise SystemExit("PySide6 is not installed. Install it via 'pip install PySide6' to run the experimental DBC / CAN Workspace.")

    project_root = args.project_root if args.project_root.is_absolute() else Path.cwd() / args.project_root
    device_root = None
    if args.device_root:
        device_root = args.device_root if args.device_root.is_absolute() else Path.cwd() / args.device_root
    registry = None
    if args.registry:
        registry = args.registry if args.registry.is_absolute() else Path.cwd() / args.registry

    app = QtWidgets.QApplication(sys.argv)
    controller = DbcCanWorkspaceController(project_root, device_root=device_root)
    window = DbcCanWorkspaceWindow(
        controller,
        device=args.device,
        registry=registry,
        initial_tab=args.tab,
        initial_filter=args.channel_filter,
        show_import_dialog=args.import_dialog,
    )
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
