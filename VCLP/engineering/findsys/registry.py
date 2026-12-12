"""Read-only ICD-12 host discovery and explicit connection admission."""

from dataclasses import dataclass
from ipaddress import ip_address
from uuid import UUID, uuid5


@dataclass(frozen=True)
class Device:
    identity: UUID
    boot: UUID
    firmware: str
    generation: int
    catalog_hash: str
    capabilities: frozenset
    endpoint: tuple

    def __post_init__(self):
        if (not isinstance(self.identity, UUID) or not self.identity.int
                or not isinstance(self.boot, UUID) or not self.boot.int
                or not isinstance(self.firmware, str) or not self.firmware
                or type(self.generation) is not int or self.generation < 1
                or not isinstance(self.catalog_hash, str) or len(self.catalog_hash) != 64
                or any(c not in "0123456789abcdef" for c in self.catalog_hash)):
            raise ValueError("invalid device identity or compatibility data")
        object.__setattr__(self, "endpoint", manual_endpoint(*self.endpoint))

    @property
    def incarnation(self):
        return self.boot, self.generation, self.catalog_hash


def manual_endpoint(address, port):
    host = ip_address(address)
    if host.is_unspecified or host.is_multicast or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("invalid unicast Engineering endpoint")
    return str(host), port


def virtual_device(model, node, *, firmware, generation, catalog_hash, capabilities, endpoint):
    state = model.nodes[node]
    if not state.running:
        raise LookupError("virtual device is offline")
    return Device(uuid5(UUID(int=0), f"VCLP SIL:{model.seed}:{node}"), UUID(hex=state.boot_id),
                  firmware, generation, catalog_hash, frozenset(capabilities), endpoint)


class Discovery:
    def __init__(self, *, lease_ns, max_devices=256):
        if type(lease_ns) is not int or lease_ns <= 0:
            raise ValueError("positive discovery lease required")
        if type(max_devices) is not int or max_devices < 1:
            raise ValueError("positive discovery capacity required")
        self.lease_ns, self.max_devices = lease_ns, max_devices
        self.entries = {}

    def discover(self, replies, now_ns):
        if type(now_ns) is not int or now_ns < 0:
            raise ValueError("invalid discovery time")
        for identity, (_, expires) in tuple(self.entries.items()):
            if now_ns >= expires:
                del self.entries[identity]
        seen = {}
        for response in replies:
            if response.identity not in seen and len(seen) >= self.max_devices:
                raise ValueError("discovery response capacity exceeded")
            group = seen.setdefault(response.identity, set())
            if len(group) < 2:
                group.add(response)
        if len(self.entries.keys() | seen.keys()) > self.max_devices:
            raise ValueError("discovery registry capacity exceeded")
        for identity, group in seen.items():
            previous = self.entries.get(identity)
            if previous is not None:
                old = previous[0]
                if old is None:
                    continue
                group = {item for item in group if item.boot != old.boot or item.generation >= old.generation}
                if not group:
                    continue
                group.update([old] if any((item.endpoint, item.boot) != (old.endpoint, old.boot) for item in group) else [])
            self.entries[identity] = (next(iter(group)) if len(group) == 1 else None,
                                      now_ns + self.lease_ns)
        return tuple(self.entries)

    def identify(self, identity, now_ns):
        try:
            device, expires = self.entries[identity]
        except KeyError:
            raise LookupError("unobserved device") from None
        if now_ns >= expires:
            raise LookupError("stale discovery observation")
        if device is None:
            raise ValueError("duplicate device identity")
        return device

    def connect(self, identity, observed, now_ns, *, compatible, open_session):
        current = self.identify(identity, now_ns)
        if current.incarnation != observed.incarnation or current.endpoint != observed.endpoint:
            raise ValueError("device changed, refresh discovery")
        if not compatible(current):
            raise ValueError("device is incompatible")
        # Connection owner rechecks this incarnation during the HELLO.
        return open_session(current.endpoint, current.identity, current.incarnation)
