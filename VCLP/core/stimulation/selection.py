"""Bounded host control for typed input substitution at native dispatch."""
from dataclasses import dataclass
from math import isfinite
from struct import pack


@dataclass(frozen=True)
class Override:
    owner: object
    identity: int
    priority: int
    start_ns: int
    expires_ns: int
    points: tuple

    def select(self, now_ns):
        offset, bits = next((point for point in reversed(self.points)
                             if point[0] <= now_ns - self.start_ns))
        return self.identity, self.start_ns + offset, self.expires_ns, bits


class Selection:
    """One admitted signal, independently owned clients and bounded sequences."""

    def __init__(self):
        self._active = {}
        self._sequence = 0

    def expire(self, now_ns):
        for owner, item in tuple(self._active.items()):
            if now_ns >= item.expires_ns:
                del self._active[owner]

    def enable(self, owner, now_ns, priority, ttl_ns, points):
        self.expire(now_ns)
        if (type(priority) is not int or not 0 <= priority <= 255 or type(ttl_ns) is not int
                or not 1 <= ttl_ns <= 60 * 10**9 or now_ns + ttl_ns >= 2**64
                or not isinstance(points, list) or not 1 <= len(points) <= 64):
            raise ValueError('Stimulation outside the admitted host profile')
        compiled = []
        previous = -1
        for point in points:
            if not isinstance(point, list) or len(point) != 2:
                raise ValueError('Stimulation point must carry an offset and a value')
            offset, value = point
            if (type(offset) is not int or not previous < offset < ttl_ns or type(value) not in (int, float)
                    or (type(value) is int and value.bit_length() > 53) or not isfinite(value)):
                raise ValueError('Invalid Float64 stimulation point')
            compiled.append((offset, int.from_bytes(pack('<d', value), 'little')))
            previous = offset
        if compiled[0][0] != 0:
            raise ValueError('Stimulation must specify an initial value at offset zero')
        if any(other is not owner and item.priority == priority for other, item in self._active.items()):
            raise ValueError('Equal-priority stimulation conflict')
        if (owner not in self._active and len(self._active) >= 8) or self._sequence == 0xffffffff:
            raise ValueError('Stimulation capacity exhausted')
        self._sequence += 1
        item = Override(owner, self._sequence, priority, now_ns, now_ns + ttl_ns, tuple(compiled))
        self._active[owner] = item
        return item.identity

    def disable(self, owner):
        return self._active.pop(owner, None) is not None

    def select(self, now_ns):
        self.expire(now_ns)
        winner = max(self._active.values(), key=lambda item: item.priority, default=None)
        return winner.select(now_ns) if winner else None
