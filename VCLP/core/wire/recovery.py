"""ICD-04 host peer admission and complete one-packet group recovery.

HELLO and snapshot are received from the control transport. This module
does not assign a deployed wire encoding to control messages.
"""
from core.wire.codec import Receiver, decode


class RecoveringReceiver:
    def __init__(self, source, destination, stream, generation, catalog_hash,
                 deployment_hash, slot_types):
        if not slot_types:
            raise ValueError("complete snapshot needs an admitted group")
        self.identity = source, destination, stream, generation
        self.catalog_hash = catalog_hash
        self.deployment_hash = deployment_hash
        self.slot_types = dict(slot_types)
        self.invalidate()

    def invalidate(self):
        self.session = None
        self.receiver = None
        self.current = None

    def hello(self, session, catalog_hash, deployment_hash):
        if ((session.source, session.destination, session.stream, session.generation) != self.identity
                or catalog_hash != self.catalog_hash or deployment_hash != self.deployment_hash):
            raise ValueError("peer HELLO incompatible with admitted identities")
        self.session = session
        self.receiver = None
        self.current = None

    def snapshot(self, packet):
        if self.session is None or self.receiver is not None:
            raise ValueError("snapshot requires a pending HELLO")
        header, records = decode(packet, self.session, self.slot_types)
        slots = {record[0] for record in records}
        if len(slots) != len(records) or slots != self.slot_types.keys():
            raise ValueError("snapshot must contain each admitted slot exactly once")
        receiver = Receiver()
        receiver.install_snapshot(self.session, header.sequence)
        self.receiver = receiver
        self.current = header, records

    def accept(self, packet):
        if self.receiver is None:
            raise ValueError("peer has no usable baseline")
        header, records, gap = self.receiver.accept(packet, self.slot_types)
        if gap:
            self.invalidate()
            return False
        # A partial update is never put forward as a coherent group sample.
        slots = {record[0] for record in records}
        if len(slots) != len(records) or slots != self.slot_types.keys():
            self.invalidate()
            return False
        self.current = header, records
        return True
