"""Translate admitted virtual peer snapshots to the native host fixture."""
class NativePeerInput:
    def __init__(self, receiver, peer):
        if receiver.slot_types not in ({0: 10}, {0: 10, 1029: 10}):
            raise ValueError("native peer fixture requires its admitted f64 inputs")
        self.slots = tuple(sorted(receiver.slot_types))
        self.receiver = receiver
        self.peer = peer
        self.session = None
        self.commit = 0
        self.current = None

    def readmit(self, receiver):
        if (receiver.slot_types != self.receiver.slot_types or
                receiver.identity[:3] != self.receiver.identity[:3] or
                receiver.identity[3] <= self.receiver.identity[3]):
            raise ValueError("incompatible native peer replacement")
        self.receiver = receiver
        self.session = None
        self.current = None

    def command(self, model):
        current = self.receiver.current
        if current is None:
            self.session = None
            return f"5 {model.now_ns}"
        header, records = current
        ordered = {record[0]: record for record in records}
        _, quality, _, offset, bits = ordered[0]
        node = model.nodes[self.peer.source]
        boot = node.boot_id
        if int(boot[:16], 16) != header.boot:
            self.session = None
            return f"5 {model.now_ns}"
        # A newly installed receiver also distinguishes same-boot resnapshot.
        baseline = self.session is not self.receiver.receiver
        if not baseline and self.current is current:
            return f"6 {model.now_ns}"
        self.current = current
        self.session = self.receiver.receiver
        self.commit += 1
        command = (f"4 {model.now_ns} {int(baseline)} {boot} {header.source} {self.commit} "
                f"{header.sequence} {header.epoch} {header.base_time_ns + offset} {quality} {bits}")
        for slot in self.slots[1:]:
            _, flags, _, offset, bits = ordered[slot]
            command += f" {header.base_time_ns + offset} {flags} {bits}"
        return command
