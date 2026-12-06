"""ICD-04 revision 0.5 reference layouts; draft host profile."""

from dataclasses import dataclass
from enum import IntEnum
from struct import Struct

HEADER = Struct("<4s6BH I Q II Q HH I")
FAST32 = Struct("<HBBI")
EXT = Struct("<HBBIQ")
MAX_PAYLOAD = 1424


class PacketType(IntEnum):
    FAST32 = 0x01
    EXT = 0x02
    LOG_GROUP = 0x10
    CAN_RAW = 0x11
    EVENT = 0x12
    STATUS = 0x13
    HELLO = 0x20
    HEARTBEAT = 0x21


@dataclass(frozen=True)
class Header:
    packet_type: int
    flags: int
    source: int
    destination: int
    stream: int
    generation: int
    boot: int
    sequence: int
    epoch: int
    base_time_ns: int
    count: int


@dataclass(frozen=True)
class TimedObservation:
    """Semantic draft only. None means unavailable, including for uncertainty."""

    source_ns: int | None
    receive_ns: int | None
    uncertainty_ns: int | None
    same_time_domain: bool

    @property
    def latency_ns(self):
        if self.same_time_domain and self.source_ns is not None and self.receive_ns is not None:
            return self.receive_ns - self.source_ns
        return None
