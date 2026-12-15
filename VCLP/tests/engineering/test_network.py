from hashlib import sha256
import json
from pathlib import Path
import select
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from uuid import UUID

from engineering.network.client import Client, RemoteError
from engineering.ui.connection import ConnectionView
from engineering.network.discovery import probe
from engineering.findsys.registry import Device, Discovery

BUILD = Path("build/host")
KEYS = {"operator": "operator-test-key-00000000", "reader": "readonly-test-key-00000000"}


@unittest.skipUnless((BUILD / "vclp_virtual_runtime").is_file(), "native Virtual ECU build required")
class NetworkEngineering(unittest.TestCase):
    def start(self, root, *, seed=42, profile=None, peer=False, stimulation=False, passive_can=False):
        credentials = root / "keys.json"
        root.mkdir(exist_ok=True)
        credentials.write_text(json.dumps(KEYS))
        command = [sys.executable, "-m", "engineering.network.host", "--root", str(root),
                   "--credentials", str(credentials), "--seed", str(seed)]
        if peer:
            command.append("--peer-demo")
        if stimulation:
            command.append("--enable-stimulation")
        if passive_can:
            command.append("--passive-can-demo")
        if profile:
            command += ["--deployment-profile", str(profile)]
        process = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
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

    def test_passive_can_observation_does_not_consume_recording_frames(self):
        from mdfreader import Mdf

        with TemporaryDirectory() as folder:
            root = Path(folder)
            _, device = self.start(root, passive_can=True)
            with Client(device["endpoint"]) as recorder:
                with self.assertRaises(RemoteError):
                    recorder.call("can-observe")
                recorder.hello(device, KEYS["operator"])
                before = recorder.call("can-observe")["observed_bus_counts"][1]
                recorder.call("record-start", name="passive")
                with Client(device["endpoint"]) as reader:
                    reader.hello(device, KEYS["reader"])
                    until = monotonic() + 5
                    while monotonic() < until:
                        result = reader.call("can-observe", bus=1, identifier=0x18DAF110)
                        if result["frames"] and result["observed_bus_counts"][1] >= before + 2:
                            break
                        sleep(.025)
                    frame = result["frames"][0]
                    self.assertEqual(frame["payload"], bytes(range(64)).hex())
                    self.assertEqual((frame["direction"], frame["dlc"], frame["length"]), ("RX", 15, 64))
                    self.assertTrue(all(frame[key] for key in ("fd", "brs", "esi", "ide")))
                    self.assertLessEqual(frame["source_ns"], frame["rx_ns"])
                    self.assertIsNone(result["bus_load"])
                    with self.assertRaises(RemoteError):
                        reader.call("can-frame")
                self.assertEqual(recorder.call("record-status")["status"], "OPEN")
                closed = recorder.call("record-stop")
                self.assertEqual(closed["dropped_raw"], 0)
                data = [Mdf(str(file)) for file in (root / "recordings/passive").glob("*.mf4")]
                payloads = [bytes(payload) for part in data if "CAN_DataFrame.DataBytes" in part
                            for payload in part.get_channel_data("CAN_DataFrame.DataBytes")]
                self.assertIn(bytes(range(64)), payloads)

    def test_operator_stimulation_is_owned_by_the_connection(self):
        from struct import unpack

        with TemporaryDirectory() as folder:
            _, device = self.start(Path(folder), stimulation=True)
            with Client(device["endpoint"]) as reader, Client(device["endpoint"]) as other:
                reader.hello(device, KEYS['reader'])
                other.hello(device, KEYS['operator'])
                identity = reader.call('catalog', filter='Signal.Value0')[0]['object_id']
                args = dict(object=identity, priority=10, ttl_ns=5_000_000_000, points=[[0, 3.0]])
                with self.assertRaises(RemoteError) as denied:
                    reader.call('stim-start', **args)
                self.assertEqual(denied.exception.code, 'ACCESS_DENIED')
                reader.call('subscribe')
                with Client(device["endpoint"]) as owner:
                    owner.hello(device, KEYS['operator'])
                    source = owner.call('stim-start', **args)['source_id']
                    with self.assertRaisesRegex(RemoteError, 'Equal-priority'):
                        other.call('stim-start', **args)
                    deadline = monotonic() + 2
                    while monotonic() < deadline:
                        rows = reader.call('measure')['samples']
                        if affected := [row for row in rows if row['input_origin']['override_id'] == source]:
                            break
                        sleep(.025)
                    else:
                        self.fail('No stimulated native commit')
                    self.assertEqual(unpack('<d', affected[-1]['bits'].to_bytes(8, 'little')), (7.0,))
                deadline = monotonic() + 2
                while monotonic() < deadline and other.call('stim-status', object=identity)['source_id'] is not None:
                    sleep(.025)
                self.assertIsNone(other.call('stim-status', object=identity)['source_id'])

    def samples(self, client):
        expires = monotonic() + 3
        while monotonic() < expires:
            rows = client.call("measure")["samples"]
            if rows:
                return rows
            sleep(.025)
        self.fail("no native samples")

    def deployment_profile(self, root, *, admission=None):
        def digest(data):
            return sha256(data).hexdigest()

        fixed = [b"firmware", b"dataset", b"logging",
                 b"resources" if admission is None else json.dumps(admission[1]).encode()]
        ref = lambda data: "sha256:" + digest(data)
        manifests = [json.dumps({"deployment_id": ref(b"manifest:" + app),
                                 "project_id": str(UUID(int=1)), "variant_id": str(UUID(int=2)),
                                 "catalog_hash": ref(fixed[0]), "hardware_profile": "VCLP-HOST",
                                 "components": {"RT_A": {"firmware": ref(fixed[0]), "apps": [ref(app)]}},
                                 "dataset": ref(fixed[1]), "logging": ref(fixed[2]), "resources": ref(fixed[3]),
                                 "abi": {"major": 1, "minor": minor}})
                     for app, minor in ((b"A", 1), (b"BB", 2))]
        profile = root / "deployment-profile.json"
        profile.write_text(json.dumps({"manifest_digests": [digest(raw.encode()) for raw in manifests],
                                       "components": {digest(data): len(data) for data in fixed + [b"A", b"BB"]},
                                       "target": "RT_A", "fixed_components": [digest(data) for data in fixed],
                                       "hardware": "VCLP-HOST", "catalog": digest(fixed[0]), "abi": [1, 2],
                                       "candidates": {digest(b"A"): "A", digest(b"BB"): "B"},
                                       **({"resource_profile": admission[0]} if admission else {})}))
        return profile, manifests, fixed

    def await_link(self, client, expected):
        expiry = monotonic() + 3
        while monotonic() < expiry:
            if client.call("system-status")["health"]["link"] == expected:
                return
            sleep(.025)
        self.fail(f"peer did not reach {expected}")

    def test_catalog_uuid_delivery_uses_two_native_origins_and_original_types(self):
        from engineering.ui.desktop_services import DesktopServices

        with TemporaryDirectory() as folder:
            _, device = self.start(Path(folder))
            with Client(device['endpoint']) as client, Client(device['endpoint']) as other:
                for session in (client, other):
                    session.hello(device, KEYS['reader'])
                catalog = {row['name']: row['object_id'] for row in client.call('catalog')}
                main = catalog['Signal.Value1']
                slow = catalog['Signal.SlowSequence']
                sequence = {name.split('.')[-1]: identity for name, identity in catalog.items()
                            if name.startswith('Signal.Sequence.') and not name.startswith('Signal.Sequence.Offset')}
                self.assertEqual(len(sequence), 11)
                for identity in (main, slow, *sequence.values()):
                    client.call('subscribe', object_id=identity)
                other.call('subscribe', object_id=slow, interval_ns=20_000_000)
                with self.assertRaises(RemoteError) as rejected:
                    client.call('subscribe', object_id=catalog['Signal.Value0'])
                self.assertEqual(rejected.exception.code, 'INVALID_REQUEST')

                def observations(session, identity):
                    expires = monotonic() + 3
                    while monotonic() < expires:
                        if rows := session.call('measure', object_id=identity)['samples']:
                            return rows
                        sleep(.025)
                    self.fail(f'No native observations for {identity}')

                self.assertEqual({(row['core'], row['task']) for row in observations(client, main)}, {(0, 9)})
                for row in observations(client, slow) + observations(other, slow):
                    self.assertEqual((row['core'], row['task'], row['bits']), (1, 10, row['source_seq']))
                for kind, identity in sequence.items():
                    for row in observations(client, identity):
                        value, _ = DesktopServices.decode_sample(row)
                        expected = row['source_seq'] % 100
                        if kind == 'bool':
                            expected &= 1
                        self.assertEqual((row['core'], value), (0, expected))
                        self.assertEqual(row['boot'], UUID(device['boot']).hex)

    def test_deployment_admission_retains_mandatory_capacity_and_reports_declared_cpu(self):
        from core.admission.resources import RESOURCES

        capacity = dict.fromkeys(RESOURCES, 100)
        reserved = dict.fromkeys(RESOURCES, 0) | {"recording_queue_bytes": 60}
        profile = {"capacity": capacity, "mandatory_system": reserved, "core_budget_ppm": {"user0": 200000}}
        demands = {"resources": dict.fromkeys(RESOURCES, 0) | {"recording_queue_bytes": 41},
                   "tasks": [{"id": "test", "core": "user0", "period_ns": 10, "execution_budget_ns": 3}]}
        with TemporaryDirectory() as folder:
            config, (manifest, _), fixed = self.deployment_profile(Path(folder), admission=(profile, demands))
            _, device = self.start(Path(folder), profile=config)
            with Client(device["endpoint"]) as client:
                client.hello(device, KEYS["operator"])
                client.call("deploy-stage", manifest=manifest)
                for artifact in fixed + [b"A"]:
                    client.call("deploy-upload", manifest=manifest, digest=sha256(artifact).hexdigest(),
                                offset=0, hex=artifact.hex())
                report = client.call("deploy-resource-admission", manifest=manifest)
                self.assertEqual(report["rejections"],
                                 ["CAPACITY_EXCEEDED:recording_queue_bytes", "CPU_BUDGET_EXCEEDED:user0"])
                self.assertEqual(report["physical_timing"], "UNKNOWN")
                with self.assertRaisesRegex(RemoteError, "resources not admitted"):
                    client.call("deploy-validate", manifest=manifest)

    def test_remote_calibration_recording_and_reconnect(self):
        from mdfreader import Mdf

        with TemporaryDirectory() as folder:
            root = Path(folder)
            profile, (first_manifest, second_manifest), fixed = self.deployment_profile(root)
            process, device = self.start(root, profile=profile, peer=True)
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
                display.call("subscribe", source="peer-group")
                first = self.samples(control)[-1]
                display_first = self.samples(display)[-1]
                self.assertEqual(first["boot"], UUID(device["boot"]).hex)
                self.assertEqual(display_first["generation"], 3)
                with self.assertRaises(RemoteError) as denied:
                    display.call("record-start", name="denied")
                self.assertEqual(denied.exception.code, "ACCESS_DENIED")
                diagnostic = {sample["name"]: sample for sample in display.call("diagnostics")}
                self.assertEqual(len(diagnostic), 76)
                self.assertGreater(diagnostic["System.Can.0.Rx"]["value"], 0)
                with self.assertRaises(RemoteError) as denied:
                    display.call("deploy-activate", manifest=first_manifest, expected_generation=0)
                self.assertEqual(denied.exception.code, "ACCESS_DENIED")
                self.assertEqual(control.call("record-start", name="run")["status"], "OPEN")
                retired = str(UUID(int=911))
                base = control.call('status')['active_revision']
                gain_id = control.call('catalog', filter='Parameter.Gain')[0]['object_id']
                control.call('scalar', tx=retired, base=base, object=gain_id, value=9.0)
                control.call('prepare', tx=retired)
                for manifest, artifacts, generation in (
                        (first_manifest, fixed + [b"A"], 0), (second_manifest, [b"BB"], 3)):
                    control.call("deploy-stage", manifest=manifest)
                    for artifact in artifacts:
                        control.call("deploy-upload", manifest=manifest, digest=sha256(artifact).hexdigest(),
                                     offset=0, hex=artifact.hex())
                    control.call("deploy-validate", manifest=manifest)
                    control.call("deploy-activate", manifest=manifest, expected_generation=generation)
                self.assertEqual(display.call("deploy-readback")["values"][0], 128)
                from engineering.ui.desktop_services import DesktopServices, device_record

                desktop, recorded_device = DesktopServices(), device_record(device)
                local_manifest = root / 'local.manifest.json'
                local_manifest.write_text(first_manifest)
                review = desktop.review_deployment(recorded_device, KEYS['operator'], local_manifest)
                self.assertFalse(review['matches_active'])
                self.assertIn('RT_A', review['differences'])
                pull = desktop.pull_deployment(recorded_device, KEYS['reader'], root)
                self.assertEqual((pull['generation'], Path(pull['path'], 'manifest.json').read_text()),
                                 (4, second_manifest))
                self.assertEqual(local_manifest.read_text(), first_manifest)
                self.assertEqual(Path(pull['path'], sha256(b'BB').hexdigest()).read_bytes(), b'BB')
                control.call("deploy-rollback", manifest=first_manifest, expected_generation=4)
                self.assertEqual(display.call("deploy-readback")["values"][0], 43)
                with self.assertRaises(RemoteError) as fenced_pull:
                    display.call('deploy-artifact-read', expected_generation=4, offset=0,
                                 digest=sha256(b'BB').hexdigest())
                self.assertEqual(fenced_pull.exception.code, 'STALE_GENERATION')
                with self.assertRaises(RemoteError) as fenced:
                    control.call('activate', tx=retired)
                self.assertEqual(fenced.exception.code, 'STALE_GENERATION')
                self.assertEqual(control.call('status')['active_revision'], base)
                self.assertEqual(control.call('abort', tx=retired), 'ABORTED')
                peer_rows = display.call("measure", source="peer-group")["samples"]
                self.assertTrue(any(group["valid"] and len(group["values"]) == 2 for group in peer_rows))
                control.call("peer-fault", fault="link_down")
                self.await_link(display, "UNAVAILABLE")
                invalid = display.call("measure", source="peer-group")["samples"]
                self.assertEqual([row["valid"] for row in invalid], [False])
                self.assertEqual(display.call("system-status")["health"]["time"]["quality"], "PARTITIONED")
                control.call("peer-fault", fault="link_up")
                self.await_link(display, "SYNCHRONIZED")
                recovered = display.call("measure", source="peer-group")["samples"]
                self.assertTrue(recovered[-1]["valid"])
                sleep(.08)
                base = control.call("status")["active_revision"]
                tx = str(UUID(int=4400))
                control.call("cell", tx=tx, base=base, object=str(UUID(int=5)), coordinates=[1, 1], value=8.)
                control.call("prepare", tx=tx)
                self.assertEqual(control.call("activate", tx=tx), "APPLIED")
                sleep(.1)
            with subprocess.Popen([sys.executable, "-m", "engineering.network", "--port",
                                   str(device["endpoint"][1]), "--credentials", str(root / "keys.json")],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as client:
                try:
                    client.stdin.write('{"command":"system-status"}\n')
                    client.stdin.flush()
                    self.assertTrue(select.select([client.stdout], [], [], 5)[0])
                    self.assertEqual(json.loads(client.stdout.readline())["result"]["health"]["logging"], "OPEN")
                finally:
                    client.kill()
                    self.assertEqual(client.wait(timeout=5), -signal.SIGKILL)
            sleep(.08)
            with Client(device["endpoint"]) as reconnected:
                reconnected.hello(device, KEYS["operator"])
                reconnected.call("subscribe")
                measured = self.samples(reconnected)[-1]
                self.assertGreater(measured["commit"], first["commit"] + 1)
                self.assertEqual(measured["bits"], 0x401c000000000000)
                status = ConnectionView.refresh(reconnected, device)
                self.assertTrue(status.connected)
                self.assertEqual(status.health["logging"], "OPEN")
                self.assertEqual(status.health["deployment"], "COMMITTED")
                self.assertEqual(reconnected.call("deploy-status")["active_generation"], 5)
                self.assertEqual(status.health["time"]["quality"], "LOCKED")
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
