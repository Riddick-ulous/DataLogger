"""Explicit application-payload counter and CRC-8 recipe for encoded CAN TX."""
from dataclasses import dataclass, replace

from core.can.frame import CanFrame


@dataclass(frozen=True)
class Protection:
    counter_offset: int
    counter_bits: int
    crc_offset: int
    covered_offsets: tuple
    polynomial: int
    initial: int
    xor_out: int

    def __post_init__(self):
        if (any(type(n) is not int for n in (self.counter_offset, self.counter_bits, self.crc_offset,
                                            self.polynomial, self.initial, self.xor_out))
                or not 1 <= self.counter_bits <= 8 or not 0 <= self.counter_offset < 64
                or not 0 <= self.crc_offset < 64 or self.crc_offset == self.counter_offset
                or not 1 <= self.polynomial <= 255 or not all(0 <= n <= 255 for n in (self.initial, self.xor_out))
                or not isinstance(self.covered_offsets, tuple) or not 1 <= len(self.covered_offsets) <= 63
                or any(type(n) is not int or not 0 <= n < 64 for n in self.covered_offsets)
                or len(set(self.covered_offsets)) != len(self.covered_offsets)
                or self.crc_offset in self.covered_offsets or self.counter_offset not in self.covered_offsets):
            raise ValueError('Invalid application counter/CRC profile')

    def apply(self, frame, sequence):
        if (not isinstance(frame, CanFrame) or frame.remote or type(sequence) is not int or sequence < 0
                or max(self.crc_offset, *self.covered_offsets) >= len(frame.payload)):
            raise ValueError('Frame or sequence outside the counter/CRC profile')
        payload = bytearray(frame.payload)
        mask = (1 << self.counter_bits) - 1
        payload[self.counter_offset] = (payload[self.counter_offset] & ~mask) | (sequence & mask)
        crc = self.initial
        for offset in self.covered_offsets:
            crc ^= payload[offset]
            for _ in range(8):
                crc = ((crc << 1) ^ (self.polynomial if crc & 0x80 else 0)) & 0xff
        payload[self.crc_offset] = crc ^ self.xor_out
        return replace(frame, payload=bytes(payload))
