"""Serialize the approved little-endian Core V1 event envelope."""
from dataclasses import dataclass
from struct import Struct
from uuid import UUID

RECORD = Struct("<BBHHHIIQQ16sHBBIQ16s32sQQ16s")


@dataclass(frozen=True)
class CoreEvent:
    quality: int
    kind: int
    flags: int
    generation: int
    epoch: int
    first_ns: int
    sequence: int
    boot: UUID
    domain: int
    node: int
    core: int
    count: int
    last_ns: int
    subject: UUID
    artifact: bytes
    arg0: int
    arg1: int
    producer: UUID

    def encode(self):
        if not 1 <= self.kind <= 19 or not 0 <= self.flags <= 0x7f or not 0 <= self.quality < 128:
            raise ValueError("invalid Core event kind, flags or quality")
        if not self.count or self.first_ns > self.last_ns:
            raise ValueError("invalid Core event count or interval")
        if not self.flags & 2 and (self.count != 1 or self.first_ns != self.last_ns):
            raise ValueError("individual Core event must represent one instant")
        if not self.flags & 1 and (self.first_ns or self.last_ns or not self.quality & 8):
            raise ValueError("unknown source time requires TIME_UNCERTAIN")
        if len(self.artifact) != 32 or bool(any(self.artifact)) != bool(self.flags & 4):
            raise ValueError("artifact presence does not match Core event flags")
        if self.kind in (13, 14, 15, 16) and not self.flags & 4:
            raise ValueError("Core event requires an artifact reference")
        return RECORD.pack(1, self.quality, self.kind, self.flags, 0, self.generation, self.epoch,
                           self.first_ns, self.sequence, self.boot.bytes, self.domain, self.node,
                           self.core, self.count, self.last_ns, self.subject.bytes, self.artifact,
                           self.arg0, self.arg1, self.producer.bytes)
