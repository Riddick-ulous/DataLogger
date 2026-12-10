"""Host-side time evidence for ICD-06 scheduled apply admission."""
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class TimeStatus:
    domain: UUID
    epoch: int
    master: UUID
    term: int
    quality: str
    uncertainty_ns: int
    last_sync_ns: int

    def __post_init__(self):
        if not isinstance(self.domain, UUID) or not isinstance(self.master, UUID):
            raise ValueError("time domain and master boot must be UUIDs")
        values = (self.epoch, self.term, self.uncertainty_ns, self.last_sync_ns)
        if any(type(value) is not int or value < 0 for value in values) or self.epoch > 0xffffffff:
            raise ValueError("invalid time status counters")
        if self.quality not in {"LOCKED", "ACQUIRING", "HOLDOVER", "PARTITIONED", "INVALID"}:
            raise ValueError("invalid time quality")

    @property
    def generation(self):
        return self.domain, self.epoch, self.master, self.term
