"""Bounded host control for typed input substitution at native dispatch."""
from dataclasses import dataclass
from math import isfinite
from struct import pack

from contracts.catalog.model import validate_value


FORMATS = dict(zip(("u8", "i8", "u16", "i16", "u32", "i32", "u64", "i64", "f32", "f64", "bool", "enum32"),
                   ("B", "b", "H", "h", "I", "i", "Q", "q", "f", "d", "?", "i")))


@dataclass(frozen=True)
class Override:
    owner: object
    identity: int
    priority: int
    start_ns: int
    expires_ns: int
    points: tuple
    fmt: str
    linear: bool

    def select(self, now_ns):
        elapsed = now_ns - self.start_ns
        index = next(i for i in range(len(self.points) - 1, -1, -1) if self.points[i][0] <= elapsed)
        offset, value = self.points[index]
        if self.linear and index + 1 < len(self.points) and elapsed > offset:
            following, other = self.points[index + 1]
            fraction = (elapsed - offset) / (following - offset)
            value = (1 - fraction) * value + fraction * other
            offset = elapsed
        return self.identity, self.start_ns + offset, self.expires_ns, int.from_bytes(pack(self.fmt, value), 'little')


class Selection:
    """One admitted signal, independently owned clients and bounded sequences."""

    def __init__(self, schema=None, *, identity_base=0):
        self.schema = schema or {"kind": "f64", "allow_nan": False, "allow_inf": False}
        self.format = '<' + FORMATS[self.schema['kind']]
        self.identity_base = identity_base
        self._active = {}
        self._sequence = 0

    def expire(self, now_ns):
        for owner, item in tuple(self._active.items()):
            if now_ns >= item.expires_ns:
                del self._active[owner]

    def enable(self, owner, now_ns, priority, ttl_ns, points, *, linear=False):
        if (type(now_ns) is not int or now_ns < 0 or type(linear) is not bool
                or linear and self.schema['kind'] not in ('f32', 'f64')
                or type(priority) is not int or not 0 <= priority <= 255 or type(ttl_ns) is not int
                or not 1 <= ttl_ns <= 60 * 10**9 or now_ns + ttl_ns >= 2**64
                or not isinstance(points, list) or not 1 <= len(points) <= 64):
            raise ValueError('Stimulation outside the admitted host profile')
        self.expire(now_ns)
        compiled = []
        previous = -1
        for point in points:
            if not isinstance(point, list) or len(point) != 2:
                raise ValueError('Stimulation point must carry an offset and a value')
            offset, value = point
            if type(offset) is not int or not previous < offset < ttl_ns:
                raise ValueError('Invalid stimulation point offset')
            validate_value(self.schema, value)
            if self.schema['kind'] in ('f32', 'f64') and (
                    not isfinite(value) or type(value) is int and value.bit_length() > 53):
                raise ValueError('Stimulation requires finite representable points')
            compiled.append((offset, value))
            previous = offset
        if compiled[0][0] != 0:
            raise ValueError('Stimulation must specify an initial value at offset zero')
        if any(other is not owner and item.priority == priority for other, item in self._active.items()):
            raise ValueError('Equal-priority stimulation conflict')
        if (owner not in self._active and len(self._active) >= 8) or self._sequence == 0xffffffff:
            raise ValueError('Stimulation capacity exhausted')
        self._sequence += 1
        item = Override(owner, self.identity_base + self._sequence, priority, now_ns, now_ns + ttl_ns,
                        tuple(compiled), self.format, linear)
        self._active[owner] = item
        return item.identity

    def reset(self):
        self._active.clear()

    def disable(self, owner):
        return self._active.pop(owner, None) is not None

    def select(self, now_ns):
        self.expire(now_ns)
        winner = max((item for item in self._active.values() if item.start_ns <= now_ns),
                     key=lambda item: item.priority, default=None)
        return winner.select(now_ns) if winner else None
