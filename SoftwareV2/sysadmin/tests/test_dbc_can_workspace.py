from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_ROOT = REPO_ROOT / "projects" / "PICU_A100" / "firmware" / "runtime"
FIXTURE_ROOT = RUNTIME_ROOT / "tests" / "fixtures" / "dbc"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sysadmin.core.dbc_can_workspace import DbcCanWorkspaceController
from sysadmin.core.project_artifacts import build_and_push_project_artifacts
from sysadmin.tui.bios_app import DbcDirectoryTree, _dbc_browser_start_dir
from sysadmin.tui.menu_definitions import build_menu


class DbcCanWorkspaceControllerTests(unittest.TestCase):
    def test_import_action_updates_registry_and_keeps_result_visible(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "project"
            controller = DbcCanWorkspaceController(project_root)

            result = controller.import_dbc(FIXTURE_ROOT / "simple_classic.dbc", "DataLogger", "simple")

            self.assertTrue(result.ok, result.message)
            self.assertIn("Imported DBC", result.message)
            self.assertEqual(controller.last_result.message, result.message)
            registry = controller.list_dbcs()
            self.assertEqual(registry["dbc_files"][0]["id"], "simple")

    def test_import_error_is_reported_on_controller(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            controller = DbcCanWorkspaceController(Path(tmp) / "project")

            result = controller.import_dbc(FIXTURE_ROOT / "simple_classic.dbc", "", "simple")

            self.assertFalse(result.ok)
            self.assertIn("local_node", result.message)
            self.assertEqual(controller.last_result.message, result.message)

    def test_channel_add_update_and_save_layout(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "project"
            controller = DbcCanWorkspaceController(project_root)
            controller.import_dbc(FIXTURE_ROOT / "simple_classic.dbc", "DataLogger", "simple")

            channels = controller.channels(can=True, can_rx=True)
            self.assertTrue(channels)
            add_result = controller.add_channel_to_layout(channels[0].channel_id, "numeric")
            self.assertTrue(add_result.ok, add_result.message)
            widget_id = add_result.details["widget"]["id"]

            update_result = controller.update_layout_widget(
                widget_id,
                widget_type="graph",
                title="Brake Front",
                unit="bar",
                x=2,
                y=3,
                w=4,
                h=2,
            )
            self.assertTrue(update_result.ok, update_result.message)
            save_result = controller.save_live_layout()
            self.assertTrue(save_result.ok, save_result.message)
            self.assertTrue((project_root / "artefacts" / "live_layout.toml").exists())
            controller.refresh()
            self.assertEqual(controller.layout.widgets[0].widget_type, "graph")
            self.assertEqual(controller.layout.widgets[0].x, 2)

    def test_control_widget_on_non_writable_channel_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "project"
            controller = DbcCanWorkspaceController(project_root)
            controller.import_dbc(FIXTURE_ROOT / "simple_classic.dbc", "DataLogger", "simple")
            channel = controller.channels(can=True, can_rx=True)[0]

            result = controller.add_channel_to_layout(channel.channel_id, "control")

            self.assertFalse(result.ok)
            self.assertIn("writable", result.message)

    def test_push_artifacts_calls_grouped_push_function(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "project"
            device_root = Path(tmp) / "device"
            calls: list[tuple[Path, Path]] = []

            def fake_push(target: Path, project: Path) -> None:
                calls.append((target, project))

            controller = DbcCanWorkspaceController(project_root, push_func=fake_push)
            result = controller.push_artifacts(device_root)

            self.assertTrue(result.ok, result.message)
            self.assertEqual(calls, [(device_root, project_root.resolve())])

    def test_legacy_state_warns_and_blocks_rebuild_status(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "project"
            artefacts = project_root / "artefacts"
            artefacts.mkdir(parents=True, exist_ok=True)
            (artefacts / "can_signal_catalog.toml").write_text(
                """
[schema]
version = 1
source = "legacy"
source_file = "dbc/missing.dbc"
local_node = "DataLogger"

[[messages]]
network = "can0"
name = "Legacy"
can_id = "0x123"
extended = false
fd_format = false
dlc = 8
rx_observable = true
tx_capable = false
""".strip(),
                encoding="utf-8",
            )

            controller = DbcCanWorkspaceController(project_root)
            status = controller.artifact_status()

            self.assertTrue(status["legacy_can_artifacts"])
            self.assertFalse(status["rebuild_possible"])
            self.assertTrue(any("Legacy CAN artefacts" in warning for warning in status["warnings"]))


class DbcCanWorkspaceMenuTests(unittest.TestCase):
    def test_tui_menu_separates_textual_dbc_manager_and_channel_browser(self) -> None:
        sections = {section.id: section for section in build_menu()}
        actions = {action.id: action for action in sections["dbc_can_live"].actions}

        self.assertEqual(actions["open_dbc_manager"].builtin, "open_dbc_manager")
        self.assertEqual(actions["open_channel_browser"].builtin, "open_channel_browser")
        self.assertIn("launch_live_gui_editor", actions)
        self.assertNotIn("dbc_can_workspace", actions)
        self.assertNotIn("dbc_import_workspace", actions)
        self.assertNotIn("channel_browser_can", actions)
        self.assertNotIn("push_can_all_local", actions)
        advanced_labels = [action.label for action in sections["dbc_can_live"].actions if action.label.startswith("Advanced:")]
        self.assertTrue(advanced_labels)
        self.assertIn("Advanced: Experimental PySide DBC/CAN Workspace", advanced_labels)

    def test_artifacts_menu_has_consolidated_build_push_and_advanced_single_pushes(self) -> None:
        sections = {section.id: section for section in build_menu()}
        actions = {action.id: action for action in sections["artifacts"].actions}

        self.assertEqual(actions["build_push_project_artifacts"].builtin, "build_push_project_artifacts")
        self.assertIn("Build Artefacts", [action.label for action in sections["artifacts"].actions])
        self.assertIn("Push Runtime", [action.label for action in sections["artifacts"].actions])
        self.assertIn("Start Runtime", [action.label for action in sections["artifacts"].actions])
        self.assertNotIn("push_can_catalog", actions)
        self.assertNotIn("push_can_config", actions)
        self.assertTrue(actions["advanced_push_can_catalog"].label.startswith("Advanced:"))

    def test_workspace_cli_help(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-B", str(REPO_ROOT / "sysadmin" / "live" / "dbc_can_workspace.py"), "--help"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("DBC / CAN Workspace", proc.stdout)


class TextualDbcManagerTests(unittest.TestCase):
    def test_dbc_file_browser_filters_to_directories_and_dbc_files(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            root = Path(tmp)
            folder = root / "nested"
            folder.mkdir()
            dbc = root / "sample.dbc"
            dbc.write_text("VERSION \"\"\n", encoding="utf-8")
            text = root / "notes.txt"
            text.write_text("ignore\n", encoding="utf-8")

            tree = object.__new__(DbcDirectoryTree)
            visible = list(DbcDirectoryTree.filter_paths(tree, [folder, dbc, text]))

            self.assertIn(folder, visible)
            self.assertIn(dbc, visible)
            self.assertNotIn(text, visible)

    def test_dbc_file_browser_start_dir_prefers_selected_file_parent(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "project"
            source_dir = Path(tmp) / "sources"
            source_dir.mkdir(parents=True)
            dbc = source_dir / "sample.dbc"
            dbc.write_text("VERSION \"\"\n", encoding="utf-8")

            self.assertEqual(_dbc_browser_start_dir(str(dbc), project_root), source_dir.resolve())


class ProjectArtifactWorkflowTests(unittest.TestCase):
    def test_build_push_project_artifacts_rebuilds_and_pushes_grouped_files(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "project"
            import_result = DbcCanWorkspaceController(project_root).import_dbc(
                FIXTURE_ROOT / "simple_classic.dbc",
                "DataLogger",
                "simple",
            )
            self.assertTrue(import_result.ok, import_result.message)
            (project_root / "artefacts" / "configs").mkdir(parents=True, exist_ok=True)
            config_path = project_root / "artefacts" / "configs" / "default.toml"
            config_path.write_text("[config]\n", encoding="utf-8")
            log_layout_path = project_root / "artefacts" / "log_layouts" / "default.toml"
            log_layout_path.parent.mkdir(parents=True, exist_ok=True)
            log_layout_path.write_text("[log]\n", encoding="utf-8")
            (project_root / "artefacts" / "live_layout.toml").write_text("[layout]\n", encoding="utf-8")
            commands: list[list[str]] = []

            def fake_runner(cmd: list[str]):
                commands.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

            result = build_and_push_project_artifacts(
                project_root=project_root,
                device_alias="local-sim",
                registry=Path(tmp) / "findsys.toml",
                config_path=config_path,
                log_layout_path=log_layout_path,
                python=sys.executable,
                repo_root=REPO_ROOT,
                runner=fake_runner,
            )

            self.assertTrue(result.ok, result.errors)
            self.assertTrue(any("build_artifacts.py" in " ".join(cmd) for cmd in commands))
            self.assertTrue(any("device_control.py" in " ".join(cmd) and "can_apply_routing" in cmd for cmd in commands))
            self.assertIn("CAN routing applied", result.message)
            self.assertIn("config.toml", result.pushed)
            self.assertIn("dbc_registry.toml", result.pushed)
            self.assertIn("dbc/simple_classic.dbc", result.pushed)
            self.assertIn("can_signal_catalog.toml", result.pushed)
            self.assertIn("can_config.toml", result.pushed)
            self.assertIn("can_routing_config.toml", result.pushed)
            self.assertIn("live_layout.toml", result.pushed)
            self.assertIn("log_layout.toml", result.pushed)

    def test_build_push_project_artifacts_warns_on_legacy_without_registry(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "project"
            artefacts = project_root / "artefacts"
            artefacts.mkdir(parents=True, exist_ok=True)
            (artefacts / "can_signal_catalog.toml").write_text(
                """
[schema]
version = 1
source = "legacy"
source_file = "dbc/missing.dbc"
local_node = "DataLogger"

[[messages]]
network = "can0"
name = "Legacy"
can_id = "0x123"
extended = false
fd_format = false
dlc = 8
rx_observable = true
tx_capable = false
""".strip(),
                encoding="utf-8",
            )
            commands: list[list[str]] = []

            def fake_runner(cmd: list[str]):
                commands.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

            result = build_and_push_project_artifacts(
                project_root=project_root,
                device_alias="local-sim",
                registry=Path(tmp) / "findsys.toml",
                config_path=None,
                log_layout_path=None,
                python=sys.executable,
                repo_root=REPO_ROOT,
                runner=fake_runner,
            )

            self.assertTrue(result.ok, result.errors)
            self.assertTrue(any("CAN rebuild skipped" in warning for warning in result.warnings))


if __name__ == "__main__":
    unittest.main()
