"""Profile for deterministic virtual peer datagram faults."""
from dataclasses import dataclass
from hashlib import sha256


@dataclass(frozen=True)
class NetworkProfile:
    depth: int
    loss_ppm: int = 0
    jitter_ns: int = 0
    duplicate_ppm: int = 0

    def __post_init__(self):
        if (any(type(n) is not int for n in (self.depth, self.loss_ppm, self.jitter_ns, self.duplicate_ppm))
                or not 1 <= self.depth <= 256 or not 0 <= self.loss_ppm <= 1_000_000
                or not 0 <= self.duplicate_ppm <= 1_000_000 or not 0 <= self.jitter_ns <= 10**12):
            raise ValueError('Invalid virtual network profile')

    def transmission(self, seed, source, destination, sequence):
        raw = sha256(f'peer:{seed}:{source}:{destination}:{sequence}'.encode()).digest()
        loss = int.from_bytes(raw[:8], 'big') % 1_000_000 < self.loss_ppm
        return loss, int.from_bytes(raw[8:16], 'big') % (self.jitter_ns + 1)

    def duplicate(self, seed, source, destination, sequence):
        if not self.duplicate_ppm:
            return False
        raw = sha256(f'peer-duplicate:{seed}:{source}:{destination}:{sequence}'.encode()).digest()
        return int.from_bytes(raw[:8], 'big') % 1_000_000 < self.duplicate_ppm


@dataclass
class NetworkLink:
    profile: NetworkProfile
    sequence: int = 0
    pending: int = 0
    incarnation: int = 0
