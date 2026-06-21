from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = RUNTIME_ROOT.parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from can_processing.artifacts import load_can_artifact_bundle
from spi_comm.manager import create_spi_comm_manager


class CanPhase5ArtifactTests(unittest.TestCase):
    def test_loads_phase5_can_artifacts_from_project(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        self.assertEqual(bundle["local_node"], "DataLogger")
        self.assertTrue(bundle["hashes"]["signal_catalog_hash"])
        self.assertTrue(bundle["hashes"]["can_config_hash"])
        self.assertTrue(bundle["hashes"]["routing_config_hash"])
        self.assertEqual(bundle["can_config"]["can"]["default_network"], "can0")
        self.assertEqual(bundle["routing_config"]["rx_routes"][0]["can_id"], "0x120")

    def test_missing_phase5_artifacts_fall_back_to_defaults(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            bundle = load_can_artifact_bundle(Path(tmp))
        self.assertEqual(bundle["local_node"], "")
        self.assertEqual(bundle["signal_catalog"]["schema"]["source"], "none")
        self.assertFalse(bundle["can_config"]["can"]["enabled"])
        self.assertEqual(bundle["hashes"]["routing_config_hash"], "default")

    def test_manager_status_exposes_can_artifact_hashes(self) -> None:
        bundle = load_can_artifact_bundle(PROJECT_ROOT / "artefacts")
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            manager = create_spi_comm_manager(
                simulation_mode=True,
                timeout_s=0.5,
                heartbeat_interval_s=0.05,
                boot_timeout_s=0.5,
                device_root=Path(tmp),
                telemetry_enabled=False,
                can_config={"enabled": True},
                can_artifacts=bundle,
            )
            try:
                manager.start()
                snapshot = manager.status_snapshot()
                self.assertEqual(snapshot["can"]["signal_catalog_hash"], bundle["hashes"]["signal_catalog_hash"])
                self.assertEqual(snapshot["can"]["can_config_hash"], bundle["hashes"]["can_config_hash"])
                self.assertEqual(snapshot["can"]["routing_config_hash"], bundle["hashes"]["routing_config_hash"])
                self.assertEqual(snapshot["can"]["local_node"], "DataLogger")
            finally:
                manager.close()


if __name__ == "__main__":
    unittest.main()
