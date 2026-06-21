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
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import simple_toml  # type: ignore
from can_dbc_import import (
    DbcImportError,
    extract_dbc_nodes,
    import_dbc_into_project,
    list_dbc_files,
    rebuild_can_artifacts_from_registry,
    remove_dbc_from_project,
    set_dbc_enabled,
)
from can_processing.artifacts import load_can_artifact_bundle
from sysadmin.core.channel_catalog import load_channel_catalog


DIC_LIKE_DBC = """
VERSION ""
NS_ :
BS_:
BU_: ECU

BO_ 512 ADC_Config: 8 ECU
 SG_ ADC0_InputRange : 0|8@1+ (1,0) [0|255] "" Receiver

BO_ 513 ADC_ConfigStatus: 8 ECU
 SG_ ADC0_InputRange : 0|8@1+ (1,0) [0|255] "" Receiver
""".strip()


class ImportDbcTests(unittest.TestCase):
    def test_simple_toml_supports_arrays_for_can_artifacts(self) -> None:
        data = simple_toml.loads('receivers = ["DataLogger", "ECU"]\n')
        self.assertEqual(data["receivers"], ["DataLogger", "ECU"])

    def test_import_generates_catalog_config_and_routing(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            result = import_dbc_into_project(project_root, FIXTURE_ROOT / "simple_classic.dbc", "DataLogger", dbc_id="main")
            self.assertEqual(result["dbc_id"], "main")
            self.assertEqual(result["local_node"], "DataLogger")
            registry = list_dbc_files(project_root)
            self.assertEqual(registry["dbc_files"][0]["id"], "main")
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

    def test_registry_disable_enable_and_remove_rebuild_artifacts(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            import_dbc_into_project(project_root, FIXTURE_ROOT / "simple_classic.dbc", "DataLogger", dbc_id="main")

            disabled = set_dbc_enabled(project_root, "main", False)
            self.assertFalse(disabled["enabled"])
            bundle = load_can_artifact_bundle(project_root / "artefacts")
            self.assertEqual(bundle["signal_catalog"]["messages"], [])
            self.assertFalse(bundle["can_config"]["can"]["enabled"])

            enabled = set_dbc_enabled(project_root, "main", True)
            self.assertTrue(enabled["enabled"])
            bundle = load_can_artifact_bundle(project_root / "artefacts")
            self.assertEqual(len(bundle["signal_catalog"]["messages"]), 2)

            removed = remove_dbc_from_project(project_root, "main")
            self.assertTrue(removed["removed"])
            registry = list_dbc_files(project_root)
            self.assertEqual(registry["dbc_files"], [])
            bundle = load_can_artifact_bundle(project_root / "artefacts")
            self.assertEqual(bundle["signal_catalog"]["messages"], [])

    def test_list_reports_legacy_artifacts_without_registry(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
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
name = "LegacyFrame"
can_id = "0x120"
extended = false
fd_format = false
dlc = 8
rx_observable = true
tx_capable = false
""".strip(),
                encoding="utf-8",
            )

            registry = list_dbc_files(project_root)
            self.assertFalse(registry["registry_exists"])
            self.assertTrue(registry["legacy_can_artifacts"])
            self.assertEqual(registry["legacy_message_count"], 1)
            with self.assertRaisesRegex(DbcImportError, "Import the source DBC first"):
                rebuild_can_artifacts_from_registry(project_root)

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

    def test_extract_dbc_nodes_includes_signal_receivers_not_declared_in_bu(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            dbc_path = Path(tmp) / "DIC.dbc"
            dbc_path.write_text(DIC_LIKE_DBC, encoding="utf-8")

            nodes = extract_dbc_nodes(dbc_path)

            self.assertIn("ECU", nodes)
            self.assertIn("Receiver", nodes)

    def test_duplicate_signal_names_are_scoped_not_rejected(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            project_root = Path(tmp) / "PICU_A100"
            dbc_path = Path(tmp) / "DIC.dbc"
            dbc_path.write_text(DIC_LIKE_DBC, encoding="utf-8")

            result = import_dbc_into_project(project_root, dbc_path, "Receiver", dbc_id="DIC")

            self.assertEqual(result["dbc_id"], "DIC")
            self.assertTrue(any("parameter alias ADC0_InputRange duplicated" in warning for warning in result["warnings"]))
            bundle = load_can_artifact_bundle(project_root / "artefacts")
            messages = {message["name"]: message for message in bundle["signal_catalog"]["messages"]}
            self.assertEqual(messages["ADC_Config"]["signals"][0]["parameter"], "DIC.ADC_Config.ADC0_InputRange")
            self.assertEqual(messages["ADC_ConfigStatus"]["signals"][0]["parameter"], "DIC.ADC_ConfigStatus.ADC0_InputRange")

            catalog = load_channel_catalog(project_root)
            channel_ids = {channel.channel_id for channel in catalog.channels}
            self.assertIn("can0.DIC.ADC_Config.ADC0_InputRange", channel_ids)
            self.assertIn("can0.DIC.ADC_ConfigStatus.ADC0_InputRange", channel_ids)


if __name__ == "__main__":
    unittest.main()
