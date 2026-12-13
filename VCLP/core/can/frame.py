"""Typed CAN frame shared by the host TX engine and SIL transport."""
from dataclasses import dataclass

DLC_LENGTHS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)


@dataclass(frozen=True)
class CanFrame:
    identifier: int
    payload: bytes
    dlc: int
    extended: bool = False
    fd: bool = False
    brs: bool = False
    remote: bool = False

    def __post_init__(self):
        if (any(type(flag) is not bool for flag in (self.extended, self.fd, self.brs, self.remote))
                or type(self.identifier) is not int
                or not 0 <= self.identifier <= (0x1fffffff if self.extended else 0x7ff)
                or type(self.dlc) is not int or not 0 <= self.dlc <= (15 if self.fd else 8)
                or not isinstance(self.payload, bytes)
                or len(self.payload) != (0 if self.remote else DLC_LENGTHS[self.dlc])
                or (self.remote and self.fd) or (self.brs and not self.fd)):
            raise ValueError('Invalid CAN frame')

    @property
    def arbitration(self):
        # Base ID, then IDE dominance, then the 18 extension bits and RTR.
        base = self.identifier >> 18 if self.extended else self.identifier
        return base, self.extended, self.identifier & 0x3ffff if self.extended else 0, self.remote
