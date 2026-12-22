"""Framework-independent desktop requests on the existing Engineering client."""

from hashlib import file_digest
from pathlib import Path
from struct import calcsize as struct_size, unpack
from time import monotonic_ns
from uuid import UUID, uuid4

from engineering.findsys.registry import Device, Discovery, manual_endpoint
from engineering.network.client import Client
from engineering.network.discovery import probe


def endpoint(value):
    address, separator, port = value.strip().rpartition(":")
    if not separator:
        raise ValueError("Enter an IP address and port")
    return manual_endpoint(address, int(port))


def compatible(device):
    return device.firmware == "VCLP-SIL/1"


def device_record(reply):
    return Device(UUID(reply["identity"]), UUID(reply["boot"]), reply["firmware"],
                  reply["generation"], reply["catalog_hash"], frozenset(reply["capabilities"]),
                  tuple(reply["endpoint"]))


def identity(device):
    return {"identity": str(device.identity), "boot": str(device.boot), "firmware": device.firmware,
            "generation": device.generation, "catalog_hash": device.catalog_hash}


class DesktopServices:
    """Used only by the desktop worker. Dedicated live session owns its subscription."""

    def __init__(self):
        self.discovery = Discovery(lease_ns=30_000_000_000)
        self.live = {}
        self.stimulation = None

    def discover(self, addresses):
        replies, failures = [], []
        for address in dict.fromkeys(addresses):
            try:
                replies.append(device_record(probe(address, timeout=.35)))
            except (OSError, ValueError, KeyError) as error:
                failures.append(f"{address[0]}:{address[1]} — {error}")
        now = monotonic_ns()
        rows = []
        for key in self.discovery.discover(replies, now):
            try:
                device = self.discovery.identify(key, now)
                rows.append((key, device, "Compatible" if compatible(device) else "Incompatible"))
            except (LookupError, ValueError) as error:
                rows.append((key, None, str(error)))
        return rows, failures

    def identify(self, address):
        with Client(address) as client:
            return device_record(client.call("identify"))

    def verify_discovered(self, device):
        return self.discovery.identify(device.identity, monotonic_ns()) == device

    def catalog_and_status(self, device, key):
        with self.connect(device, key) as client:
            return client.call("catalog"), client.call("system-status")

    def connect(self, device, key):
        if not compatible(device):
            raise ValueError("Device firmware is incompatible with this host adapter")
        client = Client(device.endpoint)
        try:
            client.hello(identity(device), key)
        except Exception:
            client.__exit__()
            raise
        return client

    def request(self, device, key, command, **fields):
        with self.connect(device, key) as client:
            return client.call(command, **fields)

    def stimulation_request(self, device, key, command, **fields):
        if self.stimulation and self.stimulation[0] != device:
            self.close_stimulation()
        if self.stimulation is None:
            self.stimulation = device, self.connect(device, key)
        try:
            return self.stimulation[1].call(command, **fields)
        except (OSError, ConnectionError):
            self.close_stimulation()
            raise

    def close_stimulation(self):
        if self.stimulation:
            _, client = self.stimulation
            self.stimulation = None
            client.__exit__()

    def start_live(self, view_id, device, key, objects, interval_ms):
        self.close_live(view_id)
        client = self.connect(device, key)
        try:
            for object_id in objects:
                client.call("subscribe", object_id=object_id, interval_ns=interval_ms * 1_000_000, depth=16)
        except Exception:
            client.__exit__()
            raise
        self.live[view_id] = client, objects

    def poll_live(self, view_id):
        client, objects = self.live[view_id]
        results = {}
        for object_id in objects:
            data = client.call("measure", object_id=object_id)
            results[object_id] = tuple(self.decode_sample(item) for item in data["samples"]), data["dropped"]
        return results

    @staticmethod
    def decode_sample(item):
        formats = (None, 'B', 'b', 'H', 'h', 'I', 'i', 'Q', 'q', 'f', 'd', 'B', 'i')
        fmt = formats[item['type']] if 1 <= item['type'] < len(formats) else None
        if fmt is None:
            raise ValueError('Unsupported measurement scalar type')
        return unpack('<' + fmt, item['bits'].to_bytes(8, 'little')[:struct_size('<' + fmt)])[0], item

    def close_live(self, view_id=None):
        keys = tuple(self.live) if view_id is None else (view_id,)
        for key in keys:
            if key in self.live:
                client, _ = self.live.pop(key)
                client.__exit__()

    def commit_workbench(self, device, key, command, **fields):
        from engineering.common.calibration_client import apply
        with self.connect(device, key) as client:
            return apply(client, command, **fields)

    def apply_calibration(self, device, key, *, kind, object_id=None, coordinates=(), value=None, revision=None):
        tx = str(uuid4())
        with self.connect(device, key) as client:
            base = client.call("status")["active_revision"]
            if kind == "rollback":
                client.call("calibration-rollback", tx=tx, revision=revision)
            elif kind == "parameter":
                client.call("scalar", tx=tx, base=base, object=object_id, value=value)
            else:
                client.call("cell", tx=tx, base=base, object=object_id, coordinates=coordinates, value=value)
            client.call("prepare", tx=tx)
            outcome = client.call("activate", tx=tx)
            return outcome, client.call("status")["active_revision"]

    def review_deployment(self, device, key, manifest_path):
        from dataclasses import asdict
        from hashlib import sha256
        from engineering.network.client import RemoteError
        from engineering.common.deployment_review import checked_bundle, differences, read_manifest

        raw, local = read_manifest(manifest_path)
        digest = sha256(raw).hexdigest()
        with self.connect(device, key) as client:
            active = client.call('deploy-status')
            result = {'local': asdict(local) | {'project': str(local.project), 'variant': str(local.variant),
                                               'manifest_sha256': digest}, 'device': active,
                      'matches_active': active.get('active_manifest_sha256') == digest}
            if active['state'] == 'COMMITTED':
                try:
                    bundle = client.call('deploy-active-bundle', expected_generation=active['active_generation'])
                    _, device_manifest = checked_bundle(bundle, active['active_manifest_sha256'])
                    result['differences'] = differences(local, device_manifest)
                except RemoteError as error:
                    result['differences'] = {'code': error.code, 'detail': str(error)}
            for label, command, fields in (
                ('native_readback', 'deploy-readback', {}),
                ('staged_artifacts', 'deploy-stage', {'manifest': raw.decode('utf-8')}),
                ('resources', 'deploy-resource-admission', {'manifest': raw.decode('utf-8')}),
                ('admission', 'deploy-validate', {'manifest': raw.decode('utf-8')}),
            ):
                try:
                    result[label] = client.call(command, **fields)
                except RemoteError as error:
                    result[label] = {'code': error.code, 'detail': str(error)}
        return result

    def pull_deployment(self, device, key, directory):
        from engineering.common.deployment_review import pull_active

        with self.connect(device, key) as client:
            return pull_active(client, directory)

    def deploy(self, device, key, operation, manifest_path):
        with self.connect(device, key) as client:
            if operation == "status":
                return client.call("deploy-status")
            raw = Path(manifest_path).read_bytes().decode("utf-8")
            params = {"manifest": raw}
            if operation in {"activate", "rollback"}:
                params["expected_generation"] = client.call("deploy-status").get("active_generation", 0)
            return client.call("deploy-" + operation, **params)

    def upload(self, device, key, manifest_path, artifact):
        from engineering.common.deployment_review import read_manifest, upload_component

        raw, _ = read_manifest(manifest_path)
        raw = raw.decode("utf-8")
        with self.connect(device, key) as client, Path(artifact).open("rb") as source:
            digest = file_digest(source, "sha256").hexdigest()
            components = client.call("deploy-stage", manifest=raw)
            if digest not in components:
                raise ValueError("Selected file is not a component of this manifest")
            upload_component(client, raw, digest, source, components[digest])
            return client.call("deploy-stage", manifest=raw)[digest]

    def stage_project_bundle(self, device, key, manifest_path):
        from engineering.common.deployment_review import stage_bundle

        with self.connect(device, key) as client:
            return stage_bundle(client, manifest_path,
                                declare_sizes='authored-project-staging' in device.capabilities)
