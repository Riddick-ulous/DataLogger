import json
from pathlib import Path
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from uuid import UUID

from engineering.network.client import Client, RemoteError
from engineering.network.discovery import probe
from engineering.findsys.registry import Device, Discovery

BUILD = Path("build/host")
KEYS = {"operator": "operator-test-key-00000000", "reader": "readonly-test-key-00000000"}


@unittest.skipUnless((BUILD / "vclp_virtual_runtime").is_file(), "native Virtual ECU build required")
class NetworkEngineering(unittest.TestCase):
    def start(self, root, *, seed=42):
        credentials = root / "keys.json"
        root.mkdir(exist_ok=True)
        credentials.write_text(json.dumps(KEYS))
        process = subprocess.Popen([sys.executable, "-m", "engineering.network.host",
                                    "--root", str(root), "--credentials", str(credentials),
                                    "--seed", str(seed)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, process)
        self.assertTrue(select.select([process.stdout], [], [], 5)[0], "host endpoint not published")
        return process, json.loads(process.stdout.readline())

    @staticmethod
    def stop(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        process.stdout.close()

    def samples(self, client):
        expires = monotonic() + 3
        while monotonic() < expires:
            rows = client.call("measure")["samples"]
            if rows:
                return rows
            sleep(.025)
        self.fail("no native samples")

    def test_remote_calibration_recording_and_reconnect(self):
        from mdfreader import Mdf

        with TemporaryDirectory() as folder:
            root = Path(folder)
            process, device = self.start(root)
            with Client(device["endpoint"]) as control, Client(device["endpoint"]) as display:
                self.assertEqual(control.call("identify"), device)
                with self.assertRaises(RemoteError) as denied:
                    control.call("catalog")
                self.assertEqual(denied.exception.code, "ACCESS_DENIED")
                control.hello(device, KEYS["operator"])
                display.hello(device, KEYS["reader"])
                self.assertEqual(control.call("catalog", filter="Signal.Value1")[0]["name"], "Signal.Value1")
                control.call("subscribe")
                display.call("subscribe")
                first = self.samples(control)[-1]
                display_first = self.samples(display)[-1]
                self.assertEqual(first["boot"], UUID(device["boot"]).hex)
                self.assertEqual(display_first["generation"], 3)
                with self.assertRaises(RemoteError) as denied:
                    display.call("record-start", name="denied")
                self.assertEqual(denied.exception.code, "ACCESS_DENIED")
                self.assertEqual(control.call("record-start", name="run")["status"], "OPEN")
                sleep(.08)
                base = control.call("status")["active_revision"]
                tx = str(UUID(int=4400))
                control.call("cell", tx=tx, base=base, object=str(UUID(int=5)), coordinates=[1, 1], value=8.)
                control.call("prepare", tx=tx)
                self.assertEqual(control.call("activate", tx=tx), "APPLIED")
                sleep(.1)
            sleep(.08)
            with Client(device["endpoint"]) as reconnected:
                reconnected.hello(device, KEYS["operator"])
                reconnected.call("subscribe")
                measured = self.samples(reconnected)[-1]
                self.assertGreater(measured["commit"], first["commit"] + 1)
                self.assertEqual(measured["bits"], 0x401c000000000000)
                self.assertEqual(reconnected.call("system-status")["health"]["logging"], "OPEN")
                self.assertEqual(reconnected.call("record-stop")["status"], "COMPLETE")
            recorded = [value for part in sorted((root / "recordings/run").glob("segment_*.mf4"))
                        for data in [Mdf(str(part))] if "Derived" in data
                        for value in data.get_channel_data("Derived")]
            self.assertIn(5., recorded)
            self.assertIn(7., recorded)
            self.stop(process)
            self.assertEqual(process.returncode, 0)

    def test_discovery_duplicate_incompatibility_and_restart(self):
        def device_from(reply):
            return Device(UUID(reply["identity"]), UUID(reply["boot"]), reply["firmware"],
                          reply["generation"], reply["catalog_hash"], frozenset(reply["capabilities"]),
                          tuple(reply["endpoint"]))

        with TemporaryDirectory() as folder:
            root = Path(folder)
            first, static = self.start(root / "first", seed=1)
            other, different = self.start(root / "other", seed=2)
            duplicate, collision = self.start(root / "duplicate", seed=1)
            observations = [device_from(probe(item["endpoint"])) for item in (static, different, collision)]
            index = Discovery(lease_ns=5)
            index.discover(observations, 0)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                index.identify(observations[0].identity, 0)
            self.assertEqual(index.identify(observations[1].identity, 0), observations[1])
            with self.assertRaisesRegex(LookupError, "stale"):
                index.identify(observations[1].identity, 5)
            with Client(different["endpoint"]) as client:
                with self.assertRaises(RemoteError) as incompatible:
                    client.hello(different | {"firmware": "other-version"}, KEYS["reader"])
                self.assertEqual(incompatible.exception.code, "STALE_SESSION")
            self.stop(first)
            replacement, rebooted = self.start(root / "restarted", seed=1)
            self.assertEqual(rebooted["identity"], static["identity"])
            self.assertNotEqual(rebooted["boot"], static["boot"])
            with Client(rebooted["endpoint"]) as client:
                with self.assertRaises(RemoteError) as stale:
                    client.hello(static, KEYS["reader"])
                self.assertEqual(stale.exception.code, "STALE_SESSION")
                client.hello(probe(rebooted["endpoint"]), KEYS["reader"])
            for process in (other, duplicate, replacement):
                self.stop(process)
