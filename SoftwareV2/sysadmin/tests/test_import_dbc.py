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
if str(SCRIPT_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPT_ROOT))
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

import simple_toml  # type: ignore
from can_dbc_import import DbcImportError, import_dbc_into_project
from can_processing.artifacts import load_can_artifact_bundle


class ImportDbcTests(unittest.TestCase):
    def test_simple_toml_supports_arrays_for_can_artifacts(self) -> None:
        data = simple_toml.loads('receivers = ["DataLogger", "ECU"]\n')
        self.assertEqual(data["receivers"], ["DataLogger", "ECU"])

    def test_import_generates_catalog_config_and_routing(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            result = import_dbc_into_project(project_root, FIXTURE_ROOT / "simple_classic.dbc", "DataLogger")
            self.assertEqual(result["local_node"], "DataLogger")
            bundle = load_can_artifact_bundle(project_root / "artefacts")
            catalog = bundle["signal_catalog"]
            config = bundle["can_config"]
            routing = bundle["routing_config"]
            self.assertEqual(catalog["schema"]["local_node"], "DataLogger")
            self.assertEqual(catalog["messages"][0]["can_id"], "0x120")
            self.assertEqual(catalog["messages"][1]["signals"][0]["choices"]["2"], "Run")
            self.assertEqual(config["can"]["local_node"]["name"], "DataLogger")
            self.assertEqual(routing["rx_routes"][0]["can_id"], "0x120")
            self.assertEqual(routing["tx_allow"], [])

    def test_fd_message_is_marked_in_catalog(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            import_dbc_into_project(project_root, FIXTURE_ROOT / "simple_fd.dbc", "DataLogger")
            bundle = load_can_artifact_bundle(project_root / "artefacts")
            message = bundle["signal_catalog"]["messages"][0]
            self.assertTrue(message["fd_format"])
            self.assertEqual(message["dlc"], 16)

    def test_observe_all_force_and_ignore_roles(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            artefacts = project_root / "artefacts"
            artefacts.mkdir(parents=True, exist_ok=True)
            (artefacts / "can_config.toml").write_text(
                """
[can]
schema_version = 1
enabled = true
default_network = "can0"

[can.local_node]
name = "DataLogger"
observe_all = true

[can.runtime]
missing_value_policy = "mark_invalid"
invalid_value_policy = "mark_invalid"
default_rx_timeout_ms = 500
log_unknown_frames = true
accept_unknown_frames = false

[can.resources]
max_rx_filters = 64
max_tx_allowlist_entries = 64
max_routed_ids = 128
max_live_signals = 256

[can.role_overrides]
force_rx_messages = ["ControlA"]
force_tx_messages = ["0x100"]
ignore_messages = ["BroadcastState", "0x100"]

[[can.tx_enable]]
network = "can0"
message = "ControlA"
signal = "Mode"
enabled = true
""".strip(),
                encoding="utf-8",
            )
            import_dbc_into_project(project_root, FIXTURE_ROOT / "node_roles.dbc", "DataLogger")
            bundle = load_can_artifact_bundle(project_root / "artefacts")
            messages = {entry["name"]: entry for entry in bundle["signal_catalog"]["messages"]}
            self.assertFalse(messages["StatusA"]["rx_observable"])
            self.assertFalse(messages["StatusA"]["tx_capable"])
            self.assertTrue(messages["ControlA"]["rx_observable"])
            self.assertTrue(messages["ControlA"]["tx_capable"])
            self.assertFalse(messages["BroadcastState"]["rx_observable"])
            self.assertEqual(bundle["routing_config"]["tx_allow"][0]["can_id"], "0x200")

    def test_resource_limit_overflow_raises_error(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            artefacts = project_root / "artefacts"
            artefacts.mkdir(parents=True, exist_ok=True)
            (artefacts / "can_config.toml").write_text(
                """
[can]
schema_version = 1
enabled = true
default_network = "can0"

[can.local_node]
name = "DataLogger"
observe_all = true

[can.runtime]
missing_value_policy = "mark_invalid"
invalid_value_policy = "mark_invalid"
default_rx_timeout_ms = 500
log_unknown_frames = true
accept_unknown_frames = false

[can.resources]
max_rx_filters = 1
max_tx_allowlist_entries = 64
max_routed_ids = 128
max_live_signals = 256

[can.role_overrides]
force_rx_messages = []
force_tx_messages = []
ignore_messages = []
""".strip(),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(DbcImportError, "max_rx_filters"):
                import_dbc_into_project(project_root, FIXTURE_ROOT / "node_roles.dbc", "DataLogger")

    def test_invalid_dbc_raises_clear_error(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            with self.assertRaisesRegex(DbcImportError, "failed to parse DBC|no messages found"):
                import_dbc_into_project(project_root, FIXTURE_ROOT / "invalid.dbc", "DataLogger")

    def test_cli_reports_missing_local_node_cleanly(self) -> None:
        cmd = [
            sys.executable,
            str(REPO_ROOT / "sysadmin" / "scripts" / "import_dbc.py"),
            "--project-root",
            "projects/PICU_A100",
            "--dbc",
            str(FIXTURE_ROOT / "simple_classic.dbc"),
        ]
        proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--local-node is required", proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
