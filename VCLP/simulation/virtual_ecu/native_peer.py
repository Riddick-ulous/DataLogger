"""Translate admitted virtual peer snapshots to the native host fixture."""
class NativePeerInput:
    def __init__(self, receiver, peer):
        if receiver.slot_types != {0: 10}:
            raise ValueError("native peer fixture requires its single admitted f64 input")
        self.receiver = receiver
        self.peer = peer
        self.session = None
        self.commit = 0
        self.current = None

    def command(self, model):
        current = self.receiver.current
        if current is None:
            self.session = None
            return f"5 {model.now_ns}"
        header, ((_, quality, _, offset, bits),) = current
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
        return (f"4 {model.now_ns} {int(baseline)} {boot} {header.source} {self.commit} "
                f"{header.sequence} {header.epoch} {header.base_time_ns + offset} {quality} {bits}")
