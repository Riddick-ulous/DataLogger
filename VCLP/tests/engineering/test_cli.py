import json
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import UUID

BUILD = Path("build/host")


class NativeEngineeringClient(unittest.TestCase):
    def test_edit_observe_and_reject_replay_after_restart(self):
        initial = sha256((BUILD / "generated_virtual_bindings.dataset.json").read_bytes()).hexdigest()
        target = str(UUID(int=5))
        tx = str(UUID(int=4242))
        cell = dict(command="cell", tx=tx, base=initial, object=target, coordinates=[1, 1], value=8.)
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "audit.jsonl"
            def run(requests, *, editable=True):
                command = [sys.executable, "-m", "engineering.cli", "--journal", str(journal)]
                if editable:
                    command.append("--editable")
                result = subprocess.run(command, env=os.environ,
                                        input="\n".join(map(json.dumps, requests)),
                                        text=True, capture_output=True, check=True, timeout=10)
                return [json.loads(line) for line in result.stdout.splitlines()]

            self.assertIn("error", run([cell], editable=False)[0])
            replies = run([{"command": "frame"}, {"command": "measure"}, cell,
                           *[dict(command=cmd, tx=tx) for cmd in ("validate", "prepare", "activate")],
                           {"command": "frame"}, {"command": "measure"}, {"command": "active-cell"},
                           {"command": "operating-point"}])
            self.assertEqual(replies[1]["result"]["samples"][0][1], 5.)
            self.assertEqual(replies[5]["result"], "APPLIED")
            self.assertEqual(replies[7]["result"]["samples"][0][1], 7.)
            self.assertEqual([item[1]["result"] for item in replies[8]["result"]["samples"]], [0., 2.])
            self.assertEqual([item[1]["result"] for item in replies[9]["result"]["samples"]], [0., 2.])
            self.assertNotIn("cells", replies[9]["result"]["samples"][0][1])
            self.assertIn("recorded", run([cell])[0]["error"])
