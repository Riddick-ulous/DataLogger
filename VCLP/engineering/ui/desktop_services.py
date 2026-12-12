"""Framework-independent desktop requests on the existing Engineering client."""

from hashlib import file_digest
from pathlib import Path
from struct import unpack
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
        self.live = None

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

    def start_live(self, device, key, source):
        self.close_live()
        client = self.connect(device, key)
        try:
            client.call("subscribe", source=source, depth=16)
        except Exception:
            client.__exit__()
            raise
        self.live = client, source

    def poll_live(self):
        if self.live is None:
            return (), 0
        client, source = self.live
        data = client.call("measure", source=source)
        return tuple(self.decode_sample(item) for item in data["samples"]), data["dropped"]

    @staticmethod
    def decode_sample(item):
        if item["type"] != 10:
            raise ValueError("This display requires an f64 signal")
        return unpack("<d", item["bits"].to_bytes(8, "little"))[0], item

    def close_live(self):
        if self.live is not None:
            client, _ = self.live
            self.live = None
            client.__exit__()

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
        raw = Path(manifest_path).read_bytes().decode("utf-8")
        with self.connect(device, key) as client, Path(artifact).open("rb") as source:
            digest = file_digest(source, "sha256").hexdigest()
            progress = client.call("deploy-stage", manifest=raw)[digest]
            offset = progress["received"]
            source.seek(offset)
            while chunk := source.read(16 * 1024):
                offset = client.call("deploy-upload", manifest=raw, digest=digest,
                                     offset=offset, hex=chunk.hex())["received"]
            return client.call("deploy-stage", manifest=raw)[digest]
