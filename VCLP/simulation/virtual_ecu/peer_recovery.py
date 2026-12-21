"""Virtual control-carrier adapter for HELLO and automatic snapshot recovery."""
import json

from contracts.wire.format import HEADER, Header, PacketType
from core.wire.codec import Session, encode

_MARKER = b"SIM_CTL:"
_REQUEST = _MARKER + b"REQUEST "
_HELLO = _MARKER + b"HELLO "
_SNAPSHOT = _MARKER + b"SNAPSHOT "


def recovery_route(source, destination, payload):
    """Select a stream without replacing its negotiated ICD-04 checks."""
    for control in (_REQUEST, _HELLO, _SNAPSHOT):
        if payload.startswith(control):
            stream, separator, body = payload[len(control):].partition(b' ')
            if not separator or not stream.isdigit() or len(stream) > 5:
                raise ValueError('Malformed SIL recovery stream selector')
            if control == _REQUEST:
                return (destination, source, int(stream)), control + body
            return (source, destination, int(stream)), control + body
    if len(payload) < HEADER.size or not payload.startswith(b'VCLP'):
        raise ValueError('No ICD-04 recovery stream in payload')
    return (source, destination, HEADER.unpack_from(payload)[7]), payload


def carrier(control, stream, body):
    return control + str(stream).encode('ascii') + b' ' + body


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
        self.base_time_ns = None

    def _packet(self, model):
        node = model.nodes[self.source]
        base = model.source_time_ns(self.source) if self.base_time_ns is None else self.base_time_ns
        header = Header(PacketType.EXT, 0, self.source + 1, self.destination + 1,
                        self.stream, self.generation, int(node.boot_id[:16], 16),
                        self.sequence, node.clock_epoch, base, len(self.records))
        return encode(header, self.records, self.slot_types)

    def respond(self, model, delay_ns, ticket):
        node = model.nodes[self.source]
        fields = [self.source + 1, self.destination + 1, self.stream, self.generation,
                  int(node.boot_id[:16], 16), node.clock_epoch]
        hello = json.dumps([ticket, fields, self.catalog_hash, self.deployment_hash]).encode("ascii")
        model.send(self.source, self.destination, carrier(_HELLO, self.stream, hello), delay_ns)
        model.send(self.source, self.destination,
                   carrier(_SNAPSHOT, self.stream, str(ticket).encode("ascii") + b" " + self._packet(model)),
                   delay_ns)

    def publish(self, model, records, delay_ns=0, *, base_time_ns=None):
        self.records = tuple(records)
        self.base_time_ns = base_time_ns
        self.sequence = (self.sequence + 1) & 0xffffffff
        model.send(self.source, self.destination, self._packet(model), delay_ns)


class RecoveryLink:
    def __init__(self, model, peer, receiver, delay_ns=1):
        if type(delay_ns) is not int or delay_ns < 1:
            raise ValueError("positive virtual control latency required")
        self.model, self.peer, self.receiver = model, peer, receiver
        self.delay_ns = delay_ns
        self._pending = None
        self._ticket = 0

    def request(self):
        if self._pending is not None:
            return
        model, peer = self.model, self.peer
        if model.nodes[peer.source].running and model.nodes[peer.destination].running:
            self._ticket += 1
            self._pending = self._ticket
            model.send(peer.destination, peer.source,
                       carrier(_REQUEST, peer.stream, str(self._ticket).encode("ascii")), self.delay_ns)

    def invalidate(self):
        self.receiver.invalidate()
        self._pending = None

    def readmit(self, receiver):
        """Install explicitly authorized replacement identity for this host route."""
        old, new = self.receiver.identity, receiver.identity
        if (new[:3] != old[:3] or new[3] <= old[3]
                or receiver.slot_types != self.receiver.slot_types
                or receiver.current is not None or receiver.session is not None):
            raise ValueError("incompatible peer replacement admission")
        self.invalidate()
        self.receiver = receiver
        self.request()

    def deliver(self, source, payload, boot):
        if source == self.peer.destination:
            if not payload.startswith(_REQUEST):
                raise ValueError("unexpected recovery request")
            ticket = int(payload[len(_REQUEST):])
            if ticket != self._pending:
                return "peer_control_stale"
            self.peer.respond(self.model, self.delay_ns, ticket)
            return "peer_snapshot_sent"
        if payload.startswith(_HELLO):
            ticket, fields, catalog, deployment = json.loads(payload[len(_HELLO):])
            if ticket != self._pending:
                return "peer_control_stale"
            session = Session(*fields)
            if session.boot != int(boot[:16], 16):
                raise ValueError("HELLO boot mismatch")
            try:
                self.receiver.hello(session, catalog, deployment)
            except ValueError:
                self._pending = None
                raise
            return "peer_hello"
        if payload.startswith(_SNAPSHOT):
            ticket, _, packet = payload[len(_SNAPSHOT):].partition(b" ")
            if int(ticket) != self._pending:
                return "peer_control_stale"
            self._pending = None
            self.receiver.snapshot(packet)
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
