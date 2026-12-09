"""Virtual control-carrier adapter for HELLO and automatic snapshot recovery."""
import json

from contracts.wire.format import Header, PacketType
from core.wire.codec import Session, encode

_MARKER = b"SIM_CTL:"
_REQUEST = _MARKER + b"REQUEST"
_HELLO = _MARKER + b"HELLO "
_SNAPSHOT = _MARKER + b"SNAPSHOT "


class VirtualWirePeer:
    """One local producer's complete admitted group, separate from its receiver."""
    def __init__(self, source, destination, stream, generation, catalog_hash,
                 deployment_hash, slot_types, records, sequence=0xffffffff):
        self.source, self.destination = source, destination
        self.stream, self.generation = stream, generation
        self.catalog_hash, self.deployment_hash = catalog_hash, deployment_hash
        self.slot_types = dict(slot_types)
        self.records = tuple(records)
        self.sequence = sequence

    def _packet(self, model):
        node = model.nodes[self.source]
        header = Header(PacketType.EXT, 0, self.source + 1, self.destination + 1,
                        self.stream, self.generation, int(node.boot_id[:16], 16),
                        self.sequence, node.boot_count, model.now_ns, len(self.records))
        return encode(header, self.records, self.slot_types)

    def respond(self, model, delay_ns):
        node = model.nodes[self.source]
        fields = [self.source + 1, self.destination + 1, self.stream, self.generation,
                  int(node.boot_id[:16], 16), node.boot_count]
        hello = json.dumps([fields, self.catalog_hash, self.deployment_hash]).encode("ascii")
        model.send(self.source, self.destination, _HELLO + hello, delay_ns)
        model.send(self.source, self.destination, _SNAPSHOT + self._packet(model), delay_ns)

    def publish(self, model, records, delay_ns=0):
        self.records = tuple(records)
        self.sequence = (self.sequence + 1) & 0xffffffff
        model.send(self.source, self.destination, self._packet(model), delay_ns)


class RecoveryLink:
    def __init__(self, model, peer, receiver, delay_ns=1):
        if type(delay_ns) is not int or delay_ns < 1:
            raise ValueError("positive virtual control latency required")
        self.model, self.peer, self.receiver = model, peer, receiver
        self.delay_ns = delay_ns
        self._request_pending = False

    def request(self):
        if self._request_pending:
            return
        model, peer = self.model, self.peer
        if model.nodes[peer.source].running and model.nodes[peer.destination].running:
            self._request_pending = True
            model.send(peer.destination, peer.source, _REQUEST, self.delay_ns)

    def invalidate(self):
        self.receiver.invalidate()
        self._request_pending = False

    def deliver(self, source, payload, boot):
        if source == self.peer.destination:
            if payload != _REQUEST:
                raise ValueError("unexpected recovery request")
            self._request_pending = False
            self.peer.respond(self.model, self.delay_ns)
            return "peer_snapshot_sent"
        if payload.startswith(_HELLO):
            fields, catalog, deployment = json.loads(payload[len(_HELLO):])
            session = Session(*fields)
            if session.boot != int(boot[:16], 16):
                raise ValueError("HELLO boot mismatch")
            self.receiver.hello(session, catalog, deployment)
            return "peer_hello"
        if payload.startswith(_SNAPSHOT):
            self.receiver.snapshot(payload[len(_SNAPSHOT):])
            return "peer_synchronized"
        if self.receiver.current is None:
            # Fresh source data after an incomplete baseline requests one
            # new snapshot. An incompatible HELLO itself never loops.
            self.request()
            return "peer_resnapshot_requested"
        if self.receiver.accept(payload):
            return "peer_update"
        self.request()
        return "peer_resnapshot_requested"
