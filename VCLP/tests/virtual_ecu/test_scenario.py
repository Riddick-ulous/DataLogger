import json
from pathlib import Path
import tempfile
import unittest

from simulation.virtual_ecu.run_scenario import execute, run


SCENARIO = Path(__file__).resolve().parents[2] / "simulation/virtual_ecu/scenarios/peer_fault.json"


class ScenarioRunner(unittest.TestCase):
    def test_seeded_trace_replays_and_keeps_healthy_node_active(self):
        with tempfile.TemporaryDirectory() as directory:
            first = run(SCENARIO, Path(directory) / "first.json", 42)
            second = run(SCENARIO, Path(directory) / "second.json", 42)
            changed = run(SCENARIO, Path(directory) / "changed.json", 43)
            self.assertEqual(first["trace_sha256"], second["trace_sha256"])
            self.assertNotEqual(first["trace_sha256"], changed["trace_sha256"])
            self.assertEqual(first["manifest_sha256"], changed["manifest_sha256"])
            self.assertEqual([event["outcome"] for event in first["trace"]
                              if event["kind"] == "packet"],
                             ["gap", "delivered", "delivered"])
            self.assertEqual(first["trace"][-1]["kind"], "task_skipped")
            self.assertEqual(json.loads((Path(directory) / "first.json").read_text()), first)

    def test_invalid_scenario_does_not_run(self):
        payload = json.loads(SCENARIO.read_text())
        payload["events"][0]["payload_hex"] = "not hex"
        with self.assertRaisesRegex(ValueError, "hex payload"):
            execute(payload, 42)
        payload["events"][0]["payload_hex"] = "01"
        payload["events"][2]["core"] = 0
        with self.assertRaisesRegex(ValueError, "invalid user core"):
            execute(payload, 42)
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "bad.json"
            output = Path(directory) / "report.json"
            manifest.write_text(json.dumps(payload))
            with self.assertRaisesRegex(ValueError, "scenario rejected"):
                run(manifest, output, 42)
            self.assertEqual(json.loads(output.read_text())["outcome"], "fail")
