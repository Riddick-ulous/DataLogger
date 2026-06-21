from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_ROOT = REPO_ROOT / "sysadmin" / "scripts"
RUNTIME_ROOT = REPO_ROOT / "projects" / "PICU_A100" / "firmware" / "runtime"
FIXTURE_ROOT = RUNTIME_ROOT / "tests" / "fixtures" / "dbc"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SCRIPT_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPT_ROOT))

from can_dbc_import import import_dbc_into_project  # type: ignore
from sysadmin.core.channel_catalog import load_channel_catalog
from sysadmin.core.live_layout import (
    add_widget,
    load_layout,
    move_widget,
    save_layout,
    update_widget_type,
    validate_layout,
)
from sysadmin.tui.menu_definitions import build_menu


class ChannelCatalogLiveLayoutTests(unittest.TestCase):
    def test_channel_catalog_contains_can_rx_tx_and_tx_enabled(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            import_dbc_into_project(project_root, FIXTURE_ROOT / "simple_classic.dbc", "DataLogger", dbc_id="simple_classic")
            config_path = project_root / "artefacts" / "can_config.toml"
            with config_path.open("a", encoding="utf-8") as fp:
                fp.write(
                    """
[[can.tx_enable]]
network = "can0"
message = "ECU_Control"
signal = "ECU_Mode"
enabled = true
""",
                )

            catalog = load_channel_catalog(project_root)
            channels = {channel.channel_id: channel for channel in catalog.channels}
            rx = channels["can0.simple_classic.BrakePressure.BrakePressureFront"]
            tx = channels["can0.simple_classic.ECU_Control.ECU_Mode"]
            self.assertTrue(rx.rx_observable)
            self.assertFalse(rx.writable)
            self.assertTrue(tx.tx_capable)
            self.assertTrue(tx.tx_enabled)
            self.assertTrue(tx.writable)
            self.assertIn("control", tx.allowed_widget_types)

    def test_channel_catalog_reports_legacy_registry_warning(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            artefacts = project_root / "artefacts"
            artefacts.mkdir(parents=True, exist_ok=True)
            (artefacts / "can_signal_catalog.toml").write_text(
                """
[schema]
version = 1
source = "manual"
source_file = "dbc/missing.dbc"
local_node = "DataLogger"

[[messages]]
network = "can0"
dbc = "legacy"
name = "BrakePressure"
can_id = "0x120"
extended = false
fd_format = false
dlc = 8
rx_observable = true
tx_capable = false

[[messages.signals]]
name = "BrakePressureFront"
parameter = "pBrakeFront"
unit = "bar"
""".strip(),
                encoding="utf-8",
            )
            catalog = load_channel_catalog(project_root)
            self.assertTrue(any("Legacy CAN artefacts" in warning for warning in catalog.warnings))
            self.assertTrue(any("missing" in warning for warning in catalog.warnings))

    def test_live_layout_add_move_type_validate_and_reload(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            import_dbc_into_project(project_root, FIXTURE_ROOT / "simple_classic.dbc", "DataLogger", dbc_id="simple_classic")
            catalog = load_channel_catalog(project_root)
            layout = load_layout(project_root)
            widget = add_widget(layout, "can0.simple_classic.BrakePressure.BrakePressureFront", "numeric", title="Brake Front", unit="bar")
            move_widget(layout, widget.id, 2, 3, 4, 2)
            update_widget_type(layout, widget.id, "graph")
            result = validate_layout(layout, catalog)
            self.assertEqual(result["errors"], [])
            save_layout(project_root, layout)

            reloaded = load_layout(project_root)
            self.assertEqual(reloaded.widgets[0].channel_id, widget.channel_id)
            self.assertEqual(reloaded.widgets[0].widget_type, "graph")
            self.assertEqual(reloaded.widgets[0].x, 2)

    def test_control_widget_on_non_writable_channel_warns(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            import_dbc_into_project(project_root, FIXTURE_ROOT / "simple_classic.dbc", "DataLogger", dbc_id="simple_classic")
            catalog = load_channel_catalog(project_root)
            layout = load_layout(project_root)
            add_widget(layout, "can0.simple_classic.BrakePressure.BrakePressureFront", "control")
            result = validate_layout(layout, catalog)
            self.assertTrue(any("non-writable" in warning for warning in result["warnings"]))

    def test_cli_help_and_tui_hooks_exist(self) -> None:
        for script in ("dbc_browser.py", "channel_browser.py", "push_artifacts.py"):
            proc = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "sysadmin" / "scripts" / script), "--help"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
        sections = {section.id: section for section in build_menu()}
        self.assertIn("dbc_can_live", sections)
        action_ids = {action.id for action in sections["dbc_can_live"].actions}
        self.assertIn("open_dbc_manager", action_ids)
        self.assertIn("open_channel_browser", action_ids)
        self.assertIn("launch_live_gui_editor", action_ids)


if __name__ == "__main__":
    unittest.main()
