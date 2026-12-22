"""Read-only scoped XCP views over separately committed authored task outputs."""
from collections import defaultdict

from services.standards.committed_measurement import CommittedMeasurement
from services.standards.xcp_mapping import XcpAddressMap


class AuthoredXcpMeasurement:
    def __init__(self, catalog, deployment, participants, *, capacity=256):
        if not 1 <= capacity <= 256:
            raise ValueError('XCP output capacity outside the authored Host profile')
        slots = {}
        for node, participant in participants.items():
            for slot, (task, core) in participant.slots.items():
                if slot in slots:
                    raise ValueError('XCP observation requires a unique Catalog writer')
                slots[slot] = node, core, task
        identities = {identity for owner in participants.values() for identity, slot in owner.record_outputs.items()
                      if slot in slots}
        if not 1 <= len(slots) <= capacity or len(identities) != len(slots):
            raise ValueError('XCP authored bindings exceed admission')
        self.deployment, self.capacity = deployment, capacity
        self.mapping = XcpAddressMap(catalog, 1, measurement_ids=identities)
        self.slots = slots
        self.sources = {}
        self.boots = {}
        self.retired = False
        self.refresh(participants)

    def refresh(self, participants):
        """Revoke data from absent and replaced owners before accepting new releases."""
        if self.retired:
            raise PermissionError('XCP authored endpoint is retired')
        if any(node not in (1, 2) or owner.node != node or owner.deployment_id != self.deployment
               or owner.catalog.sha256 != self.mapping.catalog_hash for node, owner in participants.items()):
            raise ValueError('XCP participant does not belong to the admitted project')
        boots = {node: bytes.fromhex(owner.boot) for node, owner in participants.items()
                 if owner.process.poll() is None}
        for source in set(self.slots.values()):
            node = source[0]
            if self.boots.get(node) == boots.get(node):
                continue
            old = self.sources.pop(source, None)
            if old is not None:
                old.retire()
            if node in boots:
                self.sources[source] = CommittedMeasurement(
                    self.mapping, self.mapping.generation, self.mapping.catalog_hash,
                    extension=0x80, boot=boots[node], capacity=self.capacity)
        self.boots = boots

    def publish(self, observations):
        grouped = defaultdict(list)
        count = 0
        for row in observations:
            count += 1
            if count > self.capacity:
                raise ValueError('XCP authored observation batch exceeds admission')
            source = self.slots.get(row.slot)
            if source != (row.node, row.core, row.task) or source not in self.sources or row.boot != self.boots[row.node]:
                raise ValueError('XCP authored publication belongs to a stale or unadmitted task')
            grouped[source].append(row)
        for source, rows in grouped.items():
            self.sources[source].publish(rows)

    def _source(self, access, generation, catalog_hash):
        if self.retired:
            raise PermissionError('XCP authored endpoint is retired')
        if type(access.address) is not int or access.address - 1 not in self.slots:
            raise PermissionError('XCP address is outside the bound authored outputs')
        source = self.slots[access.address - 1]
        measurement = self.sources.get(source)
        if measurement is None:
            raise LookupError('XCP authored participant is unavailable')
        measurement.admit(access, generation, catalog_hash)
        return source, measurement

    def admit(self, access, generation, catalog_hash):
        self._source(access, generation, catalog_hash)

    def read(self, access, generation, catalog_hash):
        _, measurement = self._source(access, generation, catalog_hash)
        return measurement.read(access, generation, catalog_hash)

    def pin_reader(self):
        # The event pins each existing task commit independently. It does not
        # convert distinct RT releases into one coherent native publication.
        readers = {source: measurement.pin_reader() for source, measurement in self.sources.items()}

        def read(access, generation, catalog_hash):
            source, _ = self._source(access, generation, catalog_hash)
            if source not in readers:
                raise LookupError('XCP authored event source is unavailable')
            return readers[source](access, generation, catalog_hash)

        return read

    def retire(self):
        for measurement in self.sources.values():
            measurement.retire()
        self.retired = True
