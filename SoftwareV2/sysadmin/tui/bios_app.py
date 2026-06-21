from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, DataTable, DirectoryTree, Input, Label, ListItem, ListView, ProgressBar, RichLog, Select, Static
from rich.text import Text

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SYSADMIN_SCRIPTS))

from sysadmin.tui.menu_definitions import MenuAction, MenuSection, build_menu  # type: ignore
from sysadmin.live.layout_runtime import LayoutManager  # type: ignore
from sysadmin.core.channel_catalog import load_channel_catalog  # type: ignore
from sysadmin.core.project_artifacts import build_and_push_project_artifacts  # type: ignore
from can_dbc_import import (  # type: ignore
    DbcImportError,
    extract_dbc_nodes,
    import_dbc_into_project,
    list_dbc_files,
    rebuild_can_artifacts_from_registry,
    remove_dbc_from_project,
    set_dbc_enabled,
)
from sysadmin.scripts.findsys_helpers import (  # type: ignore
    load_registry_entries,
    resolve_path,
)
from sysadmin.scripts.session_state import get_session as load_session  # type: ignore

try:  # optional stats
    import psutil  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    psutil = None
try:  # optional windows temps
    import wmi  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    wmi = None


@dataclass
class AppContext:
    system_name: str
    project_name: str
    project_root: Path
    project_runtime: Path
    registry_path: Path
    device_alias: Optional[str]
    device_id: Optional[str]
    device_root: Path
    host: str
    port: int
    live_port: int
    config_path: Path
    log_layout_path: Path
    python: str
    live_stats_path: Path
    sessions_path: Path
    auto_live_gui: bool
    layout_id: str
    layout_page: str


class BiosApp(App):
    ENABLE_MOUSE = True
    CSS = """
    Screen {
        background: #0d1116;
        color: #d0d7de;
    }
    #top_bar {
        height: 4;
        background: #111821;
        color: #c8d1db;
        padding: 0 2;
    }
    #top_left {
        width: 1fr;
        content-align-horizontal: left;
        text-style: italic;
    }
    #top_right {
        width: 1fr;
        content-align-horizontal: right;
    }
    #layout {
        height: 1fr;
    }
    #left, #center, #right {
        border: tall #2b7bbb;
        padding: 1 1;
        background: #0b0f14;
    }
    #left {
        width: 28%;
    }
    #center {
        width: 72%;
        border: none;
        padding: 0 0;
        background: transparent;
    }
    #right {
        width: 28%;
    }
    #center_panels {
        height: 1fr;
    }
    #menu_panel, #content_panel {
        border: tall #2b7bbb;
        padding: 1 1;
        background: #0b0f14;
    }
    #menu_panel {
        width: 40%;
    }
    #content_panel {
        width: 60%;
    }
    #info_box {
        border: tall #2b7bbb;
        padding: 1 1;
        background: #0b0f14;
        margin-top: 1;
    }
    #section_title {
        text-style: bold;
        color: #c8d1db;
        margin-bottom: 1;
    }
    #status_line {
        color: #9da7b3;
        margin-bottom: 1;
    }
    #content_title {
        text-style: bold;
        color: #c8d1db;
        margin-bottom: 1;
    }
    #tip_box {
        border: tall #2b7bbb;
        padding: 1 1;
        background: #0b0f14;
        margin-top: 1;
        height: 7;
    }
    #tip_title {
        text-style: bold;
        color: #c8d1db;
        margin-bottom: 1;
    }
    #action_detail {
        color: #9da7b3;
        margin-top: 1;
        border: tall #1f6feb;
        padding: 1 1;
        background: #0b0f14;
    }
    #device_list {
        height: 1fr;
    }
    #stats_title {
        text-style: bold;
        color: #c8d1db;
        margin-top: 1;
    }
    #stats_text, #status_text {
        color: #9da7b3;
        margin-top: 1;
    }
    #log_box {
        border: tall #2b7bbb;
        padding: 1 1;
        background: #0b0f14;
        margin-top: 1;
        height: 1fr;
    }
    #log_panel {
        height: 1fr;
    }
    #help_footer {
        height: 3;
        background: #111821;
        color: #8b949e;
        padding: 0 2;
    }
    #help_footer_text {
        color: #8b949e;
    }
    #tabs {
        height: 3;
        background: #111821;
        color: #9da7b3;
        padding: 0 2;
    }
    .tab-button {
        background: #0b0f14;
        color: #9da7b3;
        border: tall #2b7bbb;
        margin-right: 1;
        padding: 0 1;
    }
    .tab-color-1 { color: #38bdf8; }
    .tab-color-2 { color: #f59e0b; }
    .tab-color-3 { color: #22c55e; }
    .tab-color-4 { color: #a855f7; }
    .tab-color-5 { color: #e11d48; }
    .tab-color-6 { color: #c084fc; }
    .tab-color-7 { color: #f97316; }
    .tab-color-8 { color: #06b6d4; }
    .tab-color-9 { color: #84cc16; }
    .tab-color-10 { color: #eab308; }
    .tab-button--active {
        background: #1f6feb;
        color: #ffffff;
    }
    .menu-item--selected {
        background: #1f6feb;
        color: #ffffff;
    }
    #stream_bar > Bar > .bar--bar,
    #stream_bar > Bar > .bar--complete {
        color: #2bbcff;
        background: #112233;
    }
    #cpu_bar > Bar > .bar--bar,
    #cpu_bar > Bar > .bar--complete {
        color: #f59e0b;
        background: #2a1f0a;
    }
    #ram_bar > Bar > .bar--bar,
    #ram_bar > Bar > .bar--complete {
        color: #a855f7;
        background: #24102f;
    }
    #data_bar > Bar > .bar--bar,
    #data_bar > Bar > .bar--complete {
        color: #22c55e;
        background: #0e2216;
    }
    #stream_bar > Bar > .bar--indeterminate,
    #cpu_bar > Bar > .bar--indeterminate,
    #ram_bar > Bar > .bar--indeterminate,
    #data_bar > Bar > .bar--indeterminate {
        color: #f97316;
        background: #201109;
    }
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
        ("escape", "back", "Back"),
        ("enter", "activate", "Activate"),
        ("up", "up", "Up"),
        ("down", "down", "Down"),
        ("tab", "next_panel", "Next panel"),
        ("shift+tab", "prev_panel", "Prev panel"),
        ("f1", "tab_1", "Tab 1"),
        ("f2", "tab_2", "Tab 2"),
        ("f3", "tab_3", "Tab 3"),
        ("f4", "tab_4", "Tab 4"),
        ("f5", "tab_5", "Tab 5"),
        ("f6", "tab_6", "Tab 6"),
        ("f7", "tab_7", "Tab 7"),
        ("f8", "tab_8", "Tab 8"),
        ("f9", "tab_9", "Tab 9"),
        ("f10", "tab_10", "Tab 10"),
    ]

    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self.context = context
        self.menu_sections = build_menu()
        self.active_section = self.menu_sections[0]
        self.active_action: Optional[MenuAction] = None
        self.status_message = ""
        self._last_frames: Optional[int] = None
        self._last_frames_ts: Optional[datetime] = None
        self._last_bytes: Optional[int] = None
        self._last_bytes_ts: Optional[datetime] = None
        self._last_temp_ts: Optional[datetime] = None
        self._cached_temp_label: str = "Temp: n/a"
        self.tab_labels = [section.label for section in self.menu_sections]
        while len(self.tab_labels) < 10:
            self.tab_labels.append(f"F{len(self.tab_labels) + 1}")
        self.active_tab = 0
        self.device_entries: list[dict] = []

    def compose(self) -> ComposeResult:
        with Horizontal(id="top_bar"):
            self.top_left = Static("", id="top_left")
            self.top_right = Static("", id="top_right")
            yield self.top_left
            yield self.top_right
        with Horizontal(id="layout"):
            with Vertical(id="center"):
                yield Label("", id="status_line")
                with Horizontal(id="center_panels"):
                    with Vertical(id="menu_panel"):
                        yield Label(self.active_section.label, id="section_title")
                        self.action_list = ListView(id="action_list")
                        yield self.action_list
                    with Vertical(id="content_panel"):
                        self.content_title = Label("Details", id="content_title")
                        yield self.content_title
                        self.content_body = Static("", id="action_detail")
                        yield self.content_body
                        self.device_list = ListView(id="device_list")
                        yield self.device_list
                        with Vertical(id="tip_box"):
                            yield Label("Tip", id="tip_title")
                            self.tip_panel = Static("")
                            yield self.tip_panel
            with Vertical(id="right"):
                with Vertical(id="info_box"):
                    yield Label("Status", id="status_title")
                    self.status_panel = Static("", id="status_text")
                    yield self.status_panel
                    yield Label("Indicators", id="indicators_title")
                    self.stream_label = Label("Stream freshness")
                    yield self.stream_label
                    self.stream_bar = ProgressBar(
                        total=100, show_percentage=True, show_eta=False, id="stream_bar"
                    )
                    yield self.stream_bar
                    yield Label("CPU load")
                    self.cpu_bar = ProgressBar(
                        total=100, show_percentage=True, show_eta=False, id="cpu_bar"
                    )
                    yield self.cpu_bar
                    yield Label("RAM load")
                    self.ram_bar = ProgressBar(
                        total=100, show_percentage=True, show_eta=False, id="ram_bar"
                    )
                    yield self.ram_bar
                    self.data_label = Label("Data rate")
                    yield self.data_label
                    self.data_bar = ProgressBar(
                        total=100, show_percentage=True, show_eta=False, id="data_bar"
                    )
                    yield self.data_bar
                    self.stats_text = Static("", id="stats_text")
                    yield self.stats_text
                with Vertical(id="log_box"):
                    yield Label("Log", id="log_title")
                    self.log_panel = RichLog(id="log_panel", max_lines=200, wrap=True)
                    yield self.log_panel
        with Horizontal(id="help_footer"):
            self.help_panel = Static("", id="help_footer_text")
            yield self.help_panel
        with Horizontal(id="tabs"):
            self.tab_buttons = []
            for index, label in enumerate(self.tab_labels, start=1):
                button = Button(
                    f"F{index} {label}",
                    id=f"tab_{index}",
                    classes=f"tab-button tab-color-{index}",
                )
                self.tab_buttons.append(button)
                yield button

    def on_mount(self) -> None:
        self._refresh_actions()
        self._render_help()
        self._render_action_detail()
        self._update_status_line()
        self._update_tabs()
        self._update_top_bar()
        self.set_focus(self.action_list)
        self.set_interval(1.0, self._tick_stats)

    def action_up(self) -> None:
        if self.focused is self.action_list:
            self.action_list.action_cursor_up()
        elif self.focused is self.device_list:
            self.device_list.action_cursor_up()

    def action_down(self) -> None:
        if self.focused is self.action_list:
            self.action_list.action_cursor_down()
        elif self.focused is self.device_list:
            self.device_list.action_cursor_down()

    def action_activate(self) -> None:
        if self.focused is self.action_list:
            self._activate_action()
        elif self.focused is self.device_list:
            self._select_device_from_list()

    def action_back(self) -> None:
        self.set_focus(self.action_list)

    def action_next_panel(self) -> None:
        if self.focused is self.action_list and self._device_list_visible():
            self.set_focus(self.device_list)
        else:
            self.set_focus(self.action_list)

    def action_prev_panel(self) -> None:
        self.action_next_panel()

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if event.list_view is self.action_list:
            index = self.action_list.index
            if index is None:
                return
            self.active_action = self.active_section.actions[index]
            self._render_help()
            self._render_tip()
            self._render_content()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view is self.action_list:
            self._activate_action()
        elif event.list_view is self.device_list:
            self._select_device_from_list()

    def on_key(self, event) -> None:  # type: ignore[override]
        if not event.key.isdigit():
            return
        index = int(event.key) - 1
        if index < 0:
            return
        if self.focused is self.device_list:
            if index < len(self.device_entries):
                self.device_list.index = index
                self._select_device_from_list()
            return
        if index < len(self.active_section.actions):
            self.action_list.index = index
            self._activate_action()

    def _set_active_section(self, index: int) -> None:
        if index < 0 or index >= len(self.menu_sections):
            return
        self.active_section = self.menu_sections[index]
        self.active_action = None
        self._refresh_actions()
        self._render_help()
        self._update_tabs()
        self.set_focus(self.action_list)

    def _refresh_actions(self) -> None:
        self.action_list.clear()
        for index, action in enumerate(self.active_section.actions, start=1):
            item = ListItem(Label(f"{index}. {action.label}"))
            self.action_list.append(item)
        self.action_list.index = 0
        self.active_action = self.active_section.actions[0] if self.active_section.actions else None
        self.query_one("#section_title", Label).update(self.active_section.label)
        self._render_tip()
        self._render_content()
        self._update_status_line()

    def _render_help(self) -> None:
        keys = [
            "Keys: 1-9 select",
            "Enter activate",
            "Tab switch panel",
            "F1-F10 tabs",
            "Esc back",
            "Q quit",
        ]
        self.help_panel.update(" | ".join(keys))

    def _render_tip(self) -> None:
        if not self.active_action:
            self.tip_panel.update("No action selected.")
            return
        if self.active_action.help_text:
            self.tip_panel.update(self.active_action.help_text)
        else:
            self.tip_panel.update("No additional hints.")

    def _render_action_detail(self) -> None:
        if not self.active_action:
            self.content_body.update("No actions configured.")
            return
        action = self.active_action
        lines = [f"{action.label}"]
        if action.help_text:
            lines.append("")
            lines.append(action.help_text)
        if action.command:
            try:
                formatted = " ".join(self._format_command(action.command))
            except Exception:
                formatted = " ".join(action.command)
            lines.append("")
            lines.append("Command:")
            lines.append(formatted)
        self.content_body.update("\n".join(lines))

    def _render_content(self) -> None:
        if (
            self.active_section.id == "connection"
            and self.active_action
            and self.active_action.builtin == "select_device"
        ):
            self.content_title.update("Devices")
            self._populate_device_list()
            self.device_list.display = True
            self.content_body.display = False
        else:
            self.device_list.display = False
            self.content_body.display = True
            self.content_title.update("Details")
            self._render_action_detail()
            if self.focused is self.device_list:
                self.set_focus(self.action_list)

    def _update_status_line(self) -> None:
        device = self.context.device_alias or "[none]"
        project = self.context.project_name or "[none]"
        status = f"Device: {device} | Project: {project} | Control: {self.context.host}:{self.context.port}"
        if self.status_message:
            status = f"{status} | {self.status_message}"
        self.query_one("#status_line", Label).update(status)

    def _update_tabs(self) -> None:
        for index, button in enumerate(self.tab_buttons):
            if index == self.active_tab:
                button.add_class("tab-button--active")
            else:
                button.remove_class("tab-button--active")

    def _update_top_bar(self) -> None:
        now = datetime.now()
        stamp = now.strftime("%Y-%m-%d %H:%M:%S")
        logo = [
            "  ____  __   __  ____    _    ____  __  __ ___ _   _ ",
            " / ___| \\ \\ / / / ___|  / \\  |  _ \\|  \\/  |_ _| \\ | |",
            " \\___ \\  \\ V /  \\___ \\ / _ \\ | | | | |\\/| || ||  \\| |",
            " |____/   |_|   |____/_/   \\_\\_| |_|_|  |_|___|_|\\_|",
        ]
        self.top_left.update("\n".join(logo))
        self.top_right.update(stamp)

    def _activate_action(self) -> None:
        index = self.action_list.index
        if index is None:
            return
        self.active_action = self.active_section.actions[index]
        self._render_help()
        self._render_tip()
        action = self.active_action
        if action.requires_device and not self.context.device_alias:
            self._set_status("Select a device first.", level="warning")
            return
        if action.builtin == "select_device":
            self._select_device_from_registry()
            return
        if action.builtin == "connect":
            self._connect_device()
            return
        if action.builtin == "exit":
            self.exit()
            return
        if action.builtin == "launch_live_gui":
            self._launch_live_gui()
            return
        if action.builtin == "open_dbc_manager":
            self.push_screen(DbcManagerScreen(self.context))
            return
        if action.builtin == "open_channel_browser":
            self.push_screen(ChannelBrowserScreen(self.context))
            return
        if action.builtin == "build_push_project_artifacts":
            self._build_push_project_artifacts()
            return
        if action.command:
            self._run_command(action)
            return
        self._set_status("No action handler implemented.", level="warning")

    def _set_status(self, message: str, level: str = "info") -> None:
        self.status_message = message
        self._update_status_line()
        self._log_message(level, message)

    def _log_message(self, level: str, message: str) -> None:
        if not hasattr(self, "log_panel"):
            return
        level_key = (level or "info").lower()
        color = "bright_blue"
        if level_key in {"warn", "warning"}:
            color = "yellow"
        elif level_key in {"error", "err"}:
            color = "red"
        stamp = datetime.now().strftime("%H:%M:%S")
        text = Text(f"[{stamp}] {message}", style=color)
        try:
            self.log_panel.write(text)
        except Exception:
            pass

    def _format_command(self, command: list[str]) -> list[str]:
        mapping = {
            "python": self.context.python,
            "repo_root": str(REPO_ROOT),
            "device_alias": self.context.device_alias or "",
            "device_root": str(self.context.device_root),
            "registry": str(self.context.registry_path),
            "project_root": str(self.context.project_root),
            "project_runtime": str(self.context.project_runtime),
            "config_path": str(self.context.config_path),
            "log_layout_path": str(self.context.log_layout_path),
        }
        formatted = []
        for part in command:
            value = part
            for key, replacement in mapping.items():
                value = value.replace(f"{{{key}}}", replacement)
            formatted.append(value)
        return formatted

    def _run_command(self, action: MenuAction) -> None:
        cmd = self._format_command(action.command or [])
        if not cmd:
            self._set_status("Command is empty.", level="warning")
            return
        if action.new_console and action.id in {"start_spi_monitor", "start_can_monitor", "heartbeat_tester"}:
            if not self._preflight_session(action.label):
                return
        self._set_status(f"Running: {action.label}", level="info")

        def _worker() -> None:
            try:
                if action.new_console and os.name == "nt":
                    creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
                    subprocess.Popen(cmd, creationflags=creationflags)
                    self.call_from_thread(self._set_status, f"Started: {' '.join(cmd)}", "info")
                    return
                result = subprocess.run(cmd, capture_output=True, text=True)
                output = result.stdout.strip() or result.stderr.strip()
                if result.returncode != 0:
                    message = output.splitlines()[-1] if output else f"Command failed ({result.returncode})"
                    self.call_from_thread(self._set_status, message, "error")
                    return
                if output:
                    message = output.splitlines()[-1]
                    try:
                        payload = json.loads(output)
                        if isinstance(payload, dict):
                            message = payload.get("message") or message
                    except Exception:
                        pass
                    self.call_from_thread(self._set_status, message, "info")
                else:
                    self.call_from_thread(self._set_status, f"Completed: {action.label}", "info")
            except Exception as exc:
                self.call_from_thread(self._set_status, f"Error: {exc}", "error")

        threading.Thread(target=_worker, daemon=True).start()

    def _build_push_project_artifacts(self) -> None:
        if not self.context.device_alias:
            self._set_status("Select a device first.", level="warning")
            return
        self._set_status("Running Build & Push Project Artefacts.", level="info")

        def _worker() -> None:
            try:
                result = build_and_push_project_artifacts(
                    project_root=self.context.project_root,
                    device_alias=self.context.device_alias or "",
                    registry=self.context.registry_path,
                    config_path=self.context.config_path,
                    log_layout_path=self.context.log_layout_path,
                    python=self.context.python,
                    repo_root=REPO_ROOT,
                )
                for warning in result.warnings:
                    self.call_from_thread(self._log_message, "warning", warning)
                for item in result.pushed:
                    self.call_from_thread(self._log_message, "info", f"Pushed: {item}")
                for error in result.errors:
                    self.call_from_thread(self._log_message, "error", error)
                self.call_from_thread(self._set_status, result.message, "info" if result.ok else "error")
            except Exception as exc:
                self.call_from_thread(self._set_status, f"Build & Push failed: {exc}", "error")

        threading.Thread(target=_worker, daemon=True).start()

    def _device_list_visible(self) -> bool:
        try:
            return bool(self.device_list.display)
        except Exception:
            return False

    def _populate_device_list(self) -> None:
        self.device_list.clear()
        entries = load_registry_entries(self.context.registry_path)
        self.device_entries = entries
        if not entries:
            self.device_list.append(ListItem(Label("No devices found in registry.")))
            return
        for index, entry in enumerate(entries, start=1):
            label = entry.get("alias") or entry.get("device_id") or "device"
            addr = entry.get("ip") or entry.get("host_ip") or "n/a"
            port = entry.get("port") or "n/a"
            status = entry.get("status") or "unknown"
            line = f"{index}. {label} ({addr}:{port}) [{status}]"
            self.device_list.append(ListItem(Label(line)))
        self.device_list.index = 0

    def _select_device_from_list(self) -> None:
        if not self.device_entries:
            self._set_status("No devices found in registry.", level="warning")
            return
        index = self.device_list.index
        if index is None or index >= len(self.device_entries):
            return
        self._apply_device_selection(self.device_entries[index])
        self.set_focus(self.action_list)

    def _select_device_from_registry(self) -> None:
        if self.active_section.id != "connection":
            self._set_status("Select the Connection tab to pick a device.", level="warning")
            return
        self._render_content()
        if self.device_entries:
            self.set_focus(self.device_list)

    def _apply_device_selection(self, selection: Optional[dict]) -> None:
        if not selection:
            self._set_status("Device selection canceled.", level="info")
            return
        self.context.device_alias = selection.get("alias") or selection.get("device_id")
        self.context.device_id = selection.get("device_id")
        root = selection.get("device_root")
        if root:
            self.context.device_root = resolve_path(Path(root))
        self._set_status(f"Selected device: {self.context.device_alias}", level="info")
        self._update_status_line()

    def _launch_live_gui(self) -> None:
        if not self.context.device_alias:
            self._set_status("Select a device first.", level="warning")
            return
        if not self._ensure_live_layout():
            self._set_status("Live layout not ready.", level="warning")
            return
        cmd = [
            self.context.python,
            str(REPO_ROOT / "sysadmin" / "live" / "live_gui.py"),
            "--device",
            self.context.device_alias,
            "--registry",
            str(self.context.registry_path),
            "--sessions-file",
            str(REPO_ROOT / "sysadmin" / "state" / "device_sessions.toml"),
            "--host",
            self.context.host,
            "--live-port",
            str(self.context.live_port),
            "--control-port",
            str(self.context.port),
            "--project-root",
            str(self.context.project_root),
        ]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        subprocess.Popen(
            cmd,
            creationflags=creationflags,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
        self._set_status("Live GUI started.", level="info")

    def _current_session(self) -> Optional[dict]:
        candidates = []
        if self.context.device_id:
            candidates.append(self.context.device_id)
        if self.context.device_alias:
            candidates.append(self.context.device_alias)
        seen = set()
        for candidate in candidates:
            key = str(candidate)
            if not key or key in seen:
                continue
            seen.add(key)
            try:
                session = load_session(key, self.context.sessions_path)
            except Exception:
                session = None
            if session:
                return session
        return None

    def _preflight_session(self, label: str) -> bool:
        if not self.context.device_alias:
            self._set_status("Select a device first.", level="warning")
            return False
        if not self._current_session():
            self._set_status(f"{label}: no active session. Connect first.", level="warning")
            return False
        result = self._run_device_control("heartbeat")
        if result is None:
            return False
        return True

    def _connect_device(self) -> None:
        if not self.context.device_alias:
            self._set_status("Select a device first.", level="warning")
            return
        result = self._run_device_control("connect")
        if not result:
            return
        session = result.get("session") if isinstance(result, dict) else None
        if session:
            slot = session.get("slot")
            self._set_status(f"Connected (slot {slot})", level="info")
        else:
            self._set_status("Connected.", level="info")
        if self._ensure_live_layout() and self.context.auto_live_gui:
            self._launch_live_gui()

    def _run_device_control(self, action: str, extra: Optional[list[str]] = None) -> Optional[dict]:
        cmd = [
            self.context.python,
            str(REPO_ROOT / "sysadmin" / "scripts" / "device_control.py"),
            action,
            "--registry",
            str(self.context.registry_path),
            "--device",
            self.context.device_alias or "",
            "--sessions-file",
            str(self.context.sessions_path),
        ]
        keys_file = REPO_ROOT / "sysadmin" / "state" / "device_keys.toml"
        if keys_file.exists():
            cmd.extend(["--keys-file", str(keys_file)])
        if extra:
            cmd.extend(extra)
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
        except Exception as exc:
            self._set_status(f"Error: {exc}", level="error")
            return None
        output = result.stdout.strip() or result.stderr.strip()
        if result.returncode != 0:
            self._set_status(output or "Connect failed.", level="error")
            return None
        if not output:
            return {}
        try:
            return json.loads(output)
        except json.JSONDecodeError:
            self._set_status(output.splitlines()[-1], level="info")
            return {}

    def _ensure_live_layout(self) -> bool:
        if not self.context.device_alias:
            return False
        try:
            manager = LayoutManager(layout_id=self.context.layout_id, default_page=self.context.layout_page)
            if self.context.layout_page:
                try:
                    manager.set_current_page(self.context.layout_page)
                except ValueError:
                    pass
            page_id = manager.current_page_id or manager.layout.default_page
            if not page_id:
                self._set_status("Layout has no page.", level="error")
                return False
            target = REPO_ROOT / "sysadmin" / "state" / f"dynamic_table_{page_id}.toml"
            artifact = manager.build_dynamic_table()
            artifact.write(target)
            extra = ["--dynamic-table", str(target), "--layout-id", manager.layout.layout_id, "--page-id", page_id]
            result = self._run_device_control("update_live_layout", extra=extra)
            return result is not None
        except Exception as exc:
            self._set_status(f"Live layout error: {exc}", level="error")
            return False

    def _tick_stats(self) -> None:
        self._update_tabs()
        self._update_top_bar()
        stats = self._load_live_stats()
        activity = 0
        age = None
        if stats and stats.get("last_receive_ts"):
            try:
                ts = datetime.fromisoformat(stats["last_receive_ts"])
                age = (datetime.now(timezone.utc) - ts).total_seconds()
            except Exception:
                age = None
            if age is not None:
                activity = max(0, int(100 - min(age * 25, 100)))
        self.stream_bar.update(progress=activity)
        cpu_value = 0.0
        ram_percent = None
        temp_label = self._cached_temp_label
        if psutil is not None:
            try:
                cpu_value = float(psutil.cpu_percent(interval=None))
            except Exception:
                cpu_value = 0.0
            try:
                mem = psutil.virtual_memory()
                ram_percent = float(mem.percent)
            except Exception:
                ram_percent = None
            now_local = datetime.now(timezone.utc)
            if (
                self._last_temp_ts is None
                or (now_local - self._last_temp_ts).total_seconds() >= 5.0
            ):
                temp_label = "Temp: n/a"
                temp_found = False
                try:
                    temps = psutil.sensors_temperatures() if hasattr(psutil, "sensors_temperatures") else {}
                    if temps:
                        entries = []
                        for sensor_list in temps.values():
                            for sensor in sensor_list:
                                current = getattr(sensor, "current", None)
                                if current is not None:
                                    entries.append(float(current))
                        if entries:
                            avg_temp = sum(entries) / len(entries)
                            temp_label = f"Temp: {avg_temp:.1f}C"
                            temp_found = True
                except Exception:
                    temp_label = "Temp: n/a"
                if not temp_found and wmi is not None and os.name == "nt":
                    try:
                        temps = wmi.WMI(namespace="root\\wmi").MSAcpi_ThermalZoneTemperature()
                        values = []
                        for entry in temps:
                            current = getattr(entry, "CurrentTemperature", None)
                            if current is None:
                                continue
                            values.append((float(current) / 10.0) - 273.15)
                        if values:
                            avg_temp = sum(values) / len(values)
                            temp_label = f"Temp: {avg_temp:.1f}C"
                    except Exception:
                        pass
                self._cached_temp_label = temp_label
                self._last_temp_ts = now_local
        self.cpu_bar.update(progress=int(cpu_value))
        if ram_percent is not None:
            self.ram_bar.update(progress=int(ram_percent))
        else:
            self.ram_bar.update(progress=0)
        fps_value: Optional[float] = None
        now = datetime.now(timezone.utc)
        if stats and stats.get("frames_received") is not None:
            try:
                frames = int(stats.get("frames_received", 0))
            except Exception:
                frames = 0
            if self._last_frames is not None and self._last_frames_ts is not None:
                dt = (now - self._last_frames_ts).total_seconds()
                if dt > 0:
                    fps_value = (frames - self._last_frames) / dt
            self._last_frames = frames
            self._last_frames_ts = now
        data_rate_kbps: Optional[float] = None
        if stats and stats.get("bytes_received") is not None:
            try:
                bytes_recv = int(stats.get("bytes_received", 0))
            except Exception:
                bytes_recv = 0
            if self._last_bytes is not None and self._last_bytes_ts is not None:
                dt = (now - self._last_bytes_ts).total_seconds()
                if dt > 0:
                    rate_bps = (bytes_recv - self._last_bytes) / dt
                    data_rate_kbps = max(0.0, rate_bps / 1024.0)
                    max_rate = 500.0
                    self.data_bar.update(
                        progress=int(min(100.0, (data_rate_kbps / max_rate) * 100.0))
                    )
            self._last_bytes = bytes_recv
            self._last_bytes_ts = now
        last_error = stats.get("last_error") if stats else ""
        err_line = f"Err: {last_error}" if last_error else ""
        if fps_value is None:
            self.stream_label.update("Stream freshness (n/a)")
        else:
            self.stream_label.update(f"Stream freshness ({fps_value:.1f} fps)")
        if data_rate_kbps is None:
            self.data_label.update("Data rate (n/a)")
        else:
            self.data_label.update(f"Data rate ({data_rate_kbps:.1f} KB/s)")
        lines = [temp_label]
        if err_line:
            lines.append(err_line)
        self.stats_text.update("\n".join([line for line in lines if line]))
        self._update_status_block(stats)

    def action_tab_1(self) -> None:
        self._select_tab(0)

    def action_tab_2(self) -> None:
        self._select_tab(1)

    def action_tab_3(self) -> None:
        self._select_tab(2)

    def action_tab_4(self) -> None:
        self._select_tab(3)

    def action_tab_5(self) -> None:
        self._select_tab(4)

    def action_tab_6(self) -> None:
        self._select_tab(5)

    def action_tab_7(self) -> None:
        self._select_tab(6)

    def action_tab_8(self) -> None:
        self._select_tab(7)

    def action_tab_9(self) -> None:
        self._select_tab(8)

    def action_tab_10(self) -> None:
        self._select_tab(9)

    def _select_tab(self, index: int) -> None:
        if index < 0 or index >= len(self.tab_labels):
            return
        self.active_tab = index
        if index < len(self.menu_sections):
            self._set_active_section(index)
        else:
            self._update_tabs()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id.startswith("tab_"):
            try:
                index = int(button_id.split("_")[1]) - 1
            except Exception:
                return
            self._select_tab(index)

    def _load_live_stats(self) -> Optional[dict]:
        path = self.context.live_stats_path
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _update_status_block(self, stats: Optional[dict]) -> None:
        lines: list[str] = []
        device = self.context.device_alias or "[none]"
        device_id = self.context.device_id or "n/a"
        lines.append(f"Device: {device}")
        lines.append(f"Device ID: {device_id}")
        session = None
        if self.context.device_alias:
            try:
                session = load_session(self.context.device_alias, self.context.sessions_path)
            except Exception:
                session = None
        if session:
            lines.append(f"Session: slot {session.get('slot')} ({session.get('client_id', 'client')})")
        else:
            lines.append("Session: none")
        entry = self._find_registry_entry()
        if entry:
            runtime = entry.get("log_state", "unknown")
            if entry.get("boot_mode_active"):
                runtime = "boot"
            elif entry.get("boot_mode_request"):
                runtime = "boot-request"
            lines.append(f"Runtime: {runtime}")
            lines.append(f"Status: {entry.get('status', 'unknown')} ({entry.get('receiver_status', 'n/a')})")
            slots = entry.get("slots") or []
            if slots:
                free = sum(1 for slot in slots if not slot.get("occupied"))
                lines.append(f"Slots: {free}/{len(slots)} free")
            if entry.get("stm_available"):
                lines.append("STM: available")
        else:
            lines.append("Runtime: n/a")
            lines.append("Status: not in registry")
        if stats and stats.get("last_error"):
            lines.append(f"Last error: {stats.get('last_error')}")
        self.status_panel.update("\n".join(lines))

    def _find_registry_entry(self) -> Optional[dict]:
        if not self.context.device_alias:
            return None
        alias = self.context.device_alias.lower()
        device_id = (self.context.device_id or "").lower()
        for entry in load_registry_entries(self.context.registry_path):
            entry_alias = (entry.get("alias") or "").lower()
            entry_id = (entry.get("device_id") or "").lower()
            if alias and alias in (entry_alias, entry_id):
                return entry
            if device_id and device_id in (entry_alias, entry_id):
                return entry
        return None


class DbcManagerScreen(Screen[None]):
    CSS = """
    DbcManagerScreen {
        background: #0d1116;
        color: #d0d7de;
    }
    #dbc_root {
        padding: 1 2;
    }
    #dbc_title {
        text-style: bold;
        margin-bottom: 1;
    }
    #dbc_table {
        height: 12;
        border: tall #2b7bbb;
    }
    #dbc_form {
        height: auto;
        margin-top: 1;
    }
    #dbc_path_row {
        height: 3;
    }
    #dbc_path {
        width: 1fr;
    }
    #dbc_result {
        height: 1fr;
        border: tall #2b7bbb;
        margin-top: 1;
    }
    """

    BINDINGS = [("escape", "back", "Back"), ("q", "back", "Back")]

    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self.context = context
        self.dbc_ids: list[str] = []
        self.loaded_nodes: list[str] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="dbc_root"):
            yield Label("DBC Manager", id="dbc_title")
            yield Label("Project DBC registry, import and rebuild status.")
            self.dbc_table = DataTable(id="dbc_table")
            yield self.dbc_table
            with Horizontal(id="dbc_buttons"):
                yield Button("Refresh", id="dbc_refresh")
                yield Button("Enable", id="dbc_enable")
                yield Button("Disable", id="dbc_disable")
                yield Button("Remove", id="dbc_remove")
                yield Button("Rebuild CAN Artefacts", id="dbc_rebuild")
                yield Button("Back", id="dbc_back")
            with Vertical(id="dbc_form"):
                yield Label("Import DBC")
                self.dbc_path_input = Input(placeholder="path\\to\\file.dbc", id="dbc_path")
                self.dbc_id_input = Input(placeholder="optional id, default from filename", id="dbc_id_input")
                self.node_select = Select([], prompt="local_node from DBC", allow_blank=True, id="dbc_node_select")
                self.manual_node_input = Input(placeholder="optional manual local_node override", id="dbc_manual_node")
                with Horizontal(id="dbc_path_row"):
                    yield self.dbc_path_input
                    yield Button("Browse .dbc", id="dbc_browse")
                yield Button("Load Nodes", id="dbc_load_nodes")
                yield self.node_select
                yield self.manual_node_input
                yield self.dbc_id_input
                yield Button("Import", id="dbc_import")
            self.result_log = RichLog(id="dbc_result", max_lines=200, wrap=True)
            yield self.result_log

    def on_mount(self) -> None:
        self.dbc_table.add_columns("id", "enabled", "path", "local_node", "messages", "signals", "warnings")
        self._refresh_dbcs()

    def action_back(self) -> None:
        self.app.pop_screen()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id == "dbc_back":
            self.action_back()
        elif button_id == "dbc_refresh":
            self._refresh_dbcs()
        elif button_id == "dbc_browse":
            self._browse_dbc_file()
        elif button_id == "dbc_load_nodes":
            self._load_nodes()
        elif button_id == "dbc_import":
            self._import_dbc()
        elif button_id == "dbc_enable":
            self._set_selected_enabled(True)
        elif button_id == "dbc_disable":
            self._set_selected_enabled(False)
        elif button_id == "dbc_remove":
            self._remove_selected()
        elif button_id == "dbc_rebuild":
            self._rebuild()

    def _browse_dbc_file(self) -> None:
        start_dir = _dbc_browser_start_dir(self.dbc_path_input.value, self.context.project_root)
        try:
            selected = _open_native_dbc_file_dialog(start_dir)
        except Exception as exc:
            self._write(f"warning: native file dialog unavailable ({exc}); using terminal browser.")
            self.app.push_screen(DbcFileBrowserScreen(start_dir), self._on_dbc_file_selected)
            return
        if selected is None:
            return
        self._on_dbc_file_selected(selected)

    def _on_dbc_file_selected(self, path: Optional[Path]) -> None:
        if path is None:
            return
        self.dbc_path_input.value = str(path)
        if not self.dbc_id_input.value.strip():
            self.dbc_id_input.value = _suggest_dbc_id(path)
        self._load_nodes()

    def _refresh_dbcs(self) -> None:
        try:
            data = list_dbc_files(self.context.project_root)
        except Exception as exc:
            self._write(f"error: {exc}")
            return
        self.dbc_table.clear()
        self.dbc_ids = []
        for entry in data.get("dbc_files", []) or []:
            dbc_id = str(entry.get("id", ""))
            self.dbc_ids.append(dbc_id)
            self.dbc_table.add_row(
                dbc_id,
                "yes" if entry.get("enabled", True) else "no",
                str(entry.get("path", "")),
                str(entry.get("local_node", "")),
                str(entry.get("messages_total", 0)),
                str(entry.get("signals_total", 0)),
                "; ".join(str(item) for item in entry.get("warnings", []) or []),
            )
        if data.get("legacy_can_artifacts"):
            self._write(
                f"warning: Legacy CAN artefacts detected ({data.get('legacy_message_count', 0)} messages). "
                "Re-import the source DBC before rebuild."
            )
        elif not self.dbc_ids:
            self._write("No DBCs registered.")
        else:
            self._write(f"Loaded {len(self.dbc_ids)} DBC registry entr{'y' if len(self.dbc_ids) == 1 else 'ies'}.")

    def _load_nodes(self) -> None:
        path = self._selected_dbc_path()
        if path is None:
            return
        try:
            nodes = extract_dbc_nodes(path)
        except Exception as exc:
            self._write(f"error: failed to read nodes: {exc}")
            return
        self.loaded_nodes = nodes
        self.node_select.set_options([(node, node) for node in nodes])
        if nodes:
            self.node_select.value = nodes[0]
            self._write("Nodes: " + ", ".join(nodes))
        else:
            self._write("warning: no DBC nodes found")
        if not self.dbc_id_input.value.strip():
            self.dbc_id_input.value = _suggest_dbc_id(path)

    def _import_dbc(self) -> None:
        path = self._selected_dbc_path()
        if path is None:
            return
        node = self.manual_node_input.value.strip()
        if not node:
            selected = self.node_select.value
            node = "" if selected == Select.BLANK else str(selected)
        if not node:
            self._write("error: local_node is required. Load nodes and select one, or enter it manually.")
            return
        if self.loaded_nodes and node not in self.loaded_nodes:
            self._write(f"warning: local_node '{node}' is not in extracted DBC nodes: {', '.join(self.loaded_nodes)}")
        dbc_id = self.dbc_id_input.value.strip() or _suggest_dbc_id(path)
        try:
            result = import_dbc_into_project(self.context.project_root, path, node, dbc_id=dbc_id)
        except DbcImportError as exc:
            self._write(f"error: {exc}")
            return
        self._write(f"imported {result.get('dbc_id')} with {result.get('messages_total', 0)} messages")
        for warning in result.get("warnings", []) or []:
            self._write(f"warning: {warning}")
        self._refresh_dbcs()

    def _set_selected_enabled(self, enabled: bool) -> None:
        dbc_id = self._selected_dbc_id()
        if not dbc_id:
            self._write("error: select a DBC row first")
            return
        try:
            result = set_dbc_enabled(self.context.project_root, dbc_id, enabled)
        except DbcImportError as exc:
            self._write(f"error: {exc}")
            return
        self._write(f"{'enabled' if enabled else 'disabled'} {dbc_id}")
        for warning in result.get("warnings", []) or []:
            self._write(f"warning: {warning}")
        self._refresh_dbcs()

    def _remove_selected(self) -> None:
        dbc_id = self._selected_dbc_id()
        if not dbc_id:
            self._write("error: select a DBC row first")
            return
        try:
            result = remove_dbc_from_project(self.context.project_root, dbc_id)
        except DbcImportError as exc:
            self._write(f"error: {exc}")
            return
        self._write(f"removed {dbc_id}")
        for warning in result.get("warnings", []) or []:
            self._write(f"warning: {warning}")
        self._refresh_dbcs()

    def _rebuild(self) -> None:
        try:
            result = rebuild_can_artifacts_from_registry(self.context.project_root)
        except DbcImportError as exc:
            self._write(f"error: {exc}")
            return
        self._write(
            f"rebuilt CAN artefacts from {result.get('enabled_dbc_files', 0)} DBC(s): "
            f"{result.get('messages_total', 0)} messages, {result.get('signals_total', 0)} signals"
        )
        for warning in result.get("warnings", []) or []:
            self._write(f"warning: {warning}")
        self._refresh_dbcs()

    def _selected_dbc_path(self) -> Optional[Path]:
        text = self.dbc_path_input.value.strip()
        if not text:
            self._write("error: enter a .dbc path first")
            return None
        path = Path(text)
        if not path.is_absolute():
            path = Path.cwd() / path
        if path.suffix.lower() != ".dbc":
            self._write(f"error: selected file is not a .dbc: {path}")
            return None
        return path

    def _selected_dbc_id(self) -> str:
        row = getattr(self.dbc_table, "cursor_row", None)
        if row is None or row < 0 or row >= len(self.dbc_ids):
            return ""
        return self.dbc_ids[row]

    def _write(self, message: str) -> None:
        self.result_log.write(message)


class DbcDirectoryTree(DirectoryTree):
    def filter_paths(self, paths):
        visible = []
        for path in paths:
            try:
                if path.is_dir() or path.suffix.lower() == ".dbc":
                    visible.append(path)
            except OSError:
                continue
        return visible


class DbcFileBrowserScreen(ModalScreen[Optional[Path]]):
    CSS = """
    DbcFileBrowserScreen {
        align: center middle;
    }
    #dbc_file_browser {
        width: 84%;
        height: 84%;
        border: tall #2b7bbb;
        background: #0b0f14;
        padding: 1 2;
    }
    #dbc_file_tree {
        height: 1fr;
        border: tall #1f6feb;
        margin-top: 1;
    }
    #dbc_file_status {
        height: 1;
        margin-top: 1;
    }
    #dbc_file_buttons {
        height: 3;
        margin-top: 1;
    }
    """

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, start_dir: Path) -> None:
        super().__init__()
        self.start_dir = start_dir

    def compose(self) -> ComposeResult:
        with Vertical(id="dbc_file_browser"):
            yield Label(f"Select DBC file: {self.start_dir}")
            yield DbcDirectoryTree(self.start_dir, id="dbc_file_tree")
            self.status_label = Label("Only .dbc files are selectable.", id="dbc_file_status")
            yield self.status_label
            with Horizontal(id="dbc_file_buttons"):
                yield Button("Cancel", id="dbc_file_cancel")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "dbc_file_cancel":
            self.dismiss(None)

    def on_directory_tree_file_selected(self, event: DirectoryTree.FileSelected) -> None:
        path = Path(event.path)
        if path.suffix.lower() != ".dbc":
            self.status_label.update(f"Not a .dbc file: {path.name}")
            return
        self.dismiss(path.resolve())


class ChannelBrowserScreen(Screen[None]):
    CSS = """
    ChannelBrowserScreen {
        background: #0d1116;
        color: #d0d7de;
    }
    #channel_root {
        padding: 1 2;
    }
    #channel_title {
        text-style: bold;
        margin-bottom: 1;
    }
    #channel_table {
        height: 1fr;
        border: tall #2b7bbb;
    }
    #channel_result {
        height: 5;
        border: tall #2b7bbb;
        margin-top: 1;
    }
    """

    BINDINGS = [("escape", "back", "Back"), ("q", "back", "Back")]

    def __init__(self, context: AppContext, *, can_only: bool = False) -> None:
        super().__init__()
        self.context = context
        self.can_only = can_only

    def compose(self) -> ComposeResult:
        with Vertical(id="channel_root"):
            yield Label("Channel Browser", id="channel_title")
            self.search_input = Input(placeholder="Search channels", id="channel_search")
            yield self.search_input
            with Horizontal(id="channel_buttons"):
                yield Button("Refresh", id="channel_refresh")
                yield Button("CAN only", id="channel_can")
                yield Button("All channels", id="channel_all")
                yield Button("Back", id="channel_back")
            self.channel_table = DataTable(id="channel_table")
            yield self.channel_table
            self.result_log = RichLog(id="channel_result", max_lines=50, wrap=True)
            yield self.result_log

    def on_mount(self) -> None:
        self.channel_table.add_columns("channel_id", "display_name", "category", "source", "unit", "R", "W", "TX", "widget", "warnings")
        self._refresh_channels()

    def action_back(self) -> None:
        self.app.pop_screen()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id == "channel_back":
            self.action_back()
        elif button_id == "channel_can":
            self.can_only = True
            self._refresh_channels()
        elif button_id == "channel_all":
            self.can_only = False
            self._refresh_channels()
        elif button_id == "channel_refresh":
            self._refresh_channels()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input is self.search_input:
            self._refresh_channels()

    def _refresh_channels(self) -> None:
        try:
            catalog = load_channel_catalog(self.context.project_root)
            channels = catalog.filter(search=self.search_input.value.strip() or None, category="CAN" if self.can_only else None)
        except Exception as exc:
            self.result_log.write(f"error: {exc}")
            return
        self.channel_table.clear()
        for channel in channels:
            self.channel_table.add_row(
                channel.channel_id,
                channel.display_name,
                channel.category,
                channel.source,
                channel.unit,
                "Y" if channel.readable else "-",
                "Y" if channel.writable else "-",
                "Y" if channel.tx_enabled else "-",
                channel.default_widget_type,
                "; ".join(channel.warnings),
            )
        self.result_log.write(f"Loaded {len(channels)} channel(s)." + (" CAN filter active." if self.can_only else ""))
        for warning in catalog.warnings:
            self.result_log.write(f"warning: {warning}")


def _suggest_dbc_id(path: Path) -> str:
    text = path.stem
    result = []
    for char in text:
        result.append(char if char.isalnum() or char in {"_", "-"} else "_")
    return "".join(result).strip("_") or "dbc"


def _dbc_browser_start_dir(raw_value: str, project_root: Path) -> Path:
    text = str(raw_value or "").strip()
    if text:
        path = Path(text)
        candidates = [path]
        if not path.is_absolute():
            candidates.append(Path.cwd() / path)
            candidates.append(project_root / path)
        for candidate in candidates:
            try:
                if candidate.is_file():
                    return candidate.parent.resolve()
                if candidate.is_dir():
                    return candidate.resolve()
                if candidate.parent.exists():
                    return candidate.parent.resolve()
            except OSError:
                continue
    for candidate in (project_root / "artefacts" / "dbc", project_root, Path.cwd()):
        try:
            if candidate.exists() and candidate.is_dir():
                return candidate.resolve()
        except OSError:
            continue
    return Path.cwd().resolve()


def _open_native_dbc_file_dialog(start_dir: Path) -> Optional[Path]:
    import tkinter as tk
    from tkinter import filedialog

    initial_dir = start_dir if start_dir.exists() else Path.cwd()
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
        root.update()
        selected = filedialog.askopenfilename(
            parent=root,
            title="Select DBC file",
            initialdir=str(initial_dir),
            filetypes=(("DBC files", "*.dbc"), ("All files", "*.*")),
        )
    finally:
        root.destroy()
    if not selected:
        return None
    return Path(selected).resolve()


class DeviceSelectScreen(ModalScreen[Optional[dict]]):
    CSS = """
    DeviceSelectScreen {
        align: center middle;
    }
    #device_list {
        width: 70%;
        height: 70%;
        border: tall #2b7bbb;
        background: #0b0f14;
        padding: 1;
    }
    """

    def __init__(self, entries: list[dict]) -> None:
        super().__init__()
        self.entries = entries

    def compose(self) -> ComposeResult:
        items: list[ListItem] = []
        for entry in self.entries:
            label = entry.get("alias") or entry.get("device_id") or "device"
            addr = entry.get("ip") or entry.get("host_ip") or "n/a"
            port = entry.get("port") or "n/a"
            items.append(ListItem(Label(f"{label} ({addr}:{port})")))
        yield ListView(*items, id="device_list")

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        index = event.list_view.index
        if index is None:
            self.dismiss(None)
            return
        if 0 <= index < len(self.entries):
            self.dismiss(self.entries[index])
        else:
            self.dismiss(None)


def build_context(context: dict) -> AppContext:
    return AppContext(
        system_name=context.get("system_name", "SysAdmin BIOS"),
        project_name=context.get("project_name", "PICU_A100"),
        project_root=Path(context["project_root"]),
        project_runtime=Path(context["project_runtime"]),
        registry_path=Path(context["registry"]),
        device_alias=context.get("device_alias"),
        device_id=context.get("device_id"),
        device_root=Path(context["device_root"]),
        host=context["host"],
        port=int(context["port"]),
        live_port=int(context["live_port"]),
        config_path=Path(context["config_path"]),
        log_layout_path=Path(context["log_layout_path"]),
        python=context["python"],
        live_stats_path=Path(context["live_stats_path"]),
        sessions_path=Path(context["sessions_path"]),
        auto_live_gui=bool(context.get("auto_live_gui", True)),
        layout_id=context.get("layout_id", "sysadmin_default"),
        layout_page=context.get("layout_page", "overview"),
    )
