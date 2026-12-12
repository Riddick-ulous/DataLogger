"""Host owner adapter for the admitted native uint64 State Region fixture."""
from struct import pack, unpack


class NativeStateRegion:
    def __init__(self, bank, checkpoint):
        self.bank, self.checkpoint = bank, checkpoint

    def stage(self):
        self.bank.send("30")
        tag, value = self.bank.reply().split()
        if tag != "state":
            raise RuntimeError("native state region unavailable")
        return self.checkpoint.stage(pack("<Q", int(value)))

    def commit(self, digest):
        self.checkpoint.commit(digest)

    def restore(self, *, previous_good=False):
        value, = unpack("<Q", self.checkpoint.restore(previous_good=previous_good))
        self.bank.send(f"31 {value}")
        if self.bank.reply() != "state restored":
            raise RuntimeError("native state restore rejected")
