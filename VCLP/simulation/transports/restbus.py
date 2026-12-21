"""Bounded logical-time restbus inputs for the existing Virtual CAN owner."""
from dataclasses import dataclass
from heapq import heappop, heappush
from random import Random

from core.can.dbc_tx import TxMessage
from core.can.frame import CanFrame


MAX_ROUTES = 32
MAX_PENDING = 256
MAX_RELEASES = 4096
MAX_TIME = 2**64 - 1


@dataclass(frozen=True)
class Route:
    bus: int
    owner: str
    codec: TxMessage
    deadline_ns: int
    interval_ns: int = 0
    jitter_ns: int = 0
    min_event_ns: int = 0

    def __post_init__(self):
        if (type(self.bus) is not int or not 0 <= self.bus < 4
                or not isinstance(self.owner, str) or not self.owner.startswith('restbus:')
                or not isinstance(self.codec, TxMessage)
                or any(type(value) is not int for value in (self.deadline_ns, self.interval_ns,
                                                            self.jitter_ns, self.min_event_ns))
                or not 0 < self.deadline_ns <= MAX_TIME
                or not 0 <= self.interval_ns <= MAX_TIME or not 0 <= self.min_event_ns <= MAX_TIME
                or not 0 <= self.jitter_ns <= self.interval_ns // 2
                or self.interval_ns and self.deadline_ns > self.interval_ns - self.jitter_ns
                or not self.interval_ns and not self.min_event_ns):
            raise ValueError('Restbus route exceeds the logical time admission profile')

    @property
    def key(self):
        return self.bus, self.codec.identifier, self.codec.extended


@dataclass
class Source:
    route: Route
    frame: CanFrame
    next_ns: int | None
    enabled: bool = True
    last_event_ns: int | None = None


@dataclass(frozen=True)
class ReplayFrame:
    offset_ns: int
    bus: int
    frame: CanFrame


class Restbus:
    """Schedule external traffic on the shared bus without owning ECU TX IDs."""

    def __init__(self, can, *, seed):
        if type(seed) is not int or not 0 <= seed < 2**64:
            raise ValueError('Invalid restbus seed')
        self.can = can
        self.random = Random(seed)
        self.sources = {}
        self.pending = []
        self.sequence = 0

    def configure(self, route, values, start_ns=None):
        frame = route.codec.encode(values)
        self.can.admit(route.bus, route.owner, frame)
        if (route.key in self.sources or len(self.sources) >= MAX_ROUTES
                or bool(route.interval_ns) != (start_ns is not None)
                or start_ns is not None and (type(start_ns) is not int
                                              or not self.can.now_ns <= start_ns < MAX_TIME)):
            raise ValueError('Restbus configuration exceeds the admitted profile')
        self.sources[route.key] = Source(route, frame, start_ns)
        return route.key

    def update(self, key, values):
        source = self.sources[key]
        source.frame = source.route.codec.encode(values)

    def enable(self, key, enabled, *, resume_ns=None):
        source = self.sources[key]
        if (type(enabled) is not bool
                or (enabled and bool(source.route.interval_ns)) != (resume_ns is not None)
                or resume_ns is not None and (type(resume_ns) is not int
                                              or not self.can.now_ns <= resume_ns < MAX_TIME)):
            raise ValueError('Restbus resume requires a new admitted release time')
        source.enabled = enabled
        source.next_ns = resume_ns
        if not enabled:
            # Scheduled events have not entered the CAN queue yet.
            waiting = [entry for entry in self.pending if entry[2] == key]
            if waiting:
                self.pending = [entry for entry in self.pending if entry[2] != key]
                self.pending.sort()

    def trigger(self, key, when_ns, values=None):
        source = self.sources[key]
        previous = source.last_event_ns
        if (not source.enabled or not source.route.min_event_ns or type(when_ns) is not int
                or not self.can.now_ns <= when_ns < MAX_TIME
                or previous is not None and when_ns - previous < source.route.min_event_ns
                or len(self.pending) >= MAX_PENDING):
            raise ValueError('Restbus event exceeds the admitted release rate or capacity')
        frame = source.frame if values is None else source.route.codec.encode(values)
        self._queue(when_ns, key, source.route.owner, frame, source.route.deadline_ns)
        source.last_event_ns = when_ns

    def replay(self, owner, frames, *, start_ns, deadline_ns):
        if (not isinstance(owner, str) or not owner.startswith('restbus:')
                or type(start_ns) is not int or type(deadline_ns) is not int
                or not self.can.now_ns <= start_ns < MAX_TIME or not 0 < deadline_ns <= MAX_TIME):
            raise ValueError('Invalid restbus replay admission')
        previous = -1
        admitted = []
        for item in frames:
            if (not isinstance(item, ReplayFrame) or type(item.offset_ns) is not int
                    or not previous <= item.offset_ns < MAX_TIME - start_ns or item.offset_ns < 0
                    or len(admitted) + len(self.pending) >= MAX_PENDING):
                raise ValueError('Restbus replay order or capacity invalid')
            self.can.admit(item.bus, owner, item.frame)
            previous = item.offset_ns
            admitted.append(item)
        for item in admitted:
            key = item.bus, item.frame.identifier, item.frame.extended
            self._queue(start_ns + item.offset_ns, key, owner, item.frame, deadline_ns)

    def _queue(self, when_ns, key, owner, frame, deadline_ns):
        self.sequence += 1
        heappush(self.pending, (when_ns, self.sequence, key, owner, frame, deadline_ns))

    def advance(self, through_ns):
        if type(through_ns) is not int or not self.can.now_ns <= through_ns <= MAX_TIME:
            raise ValueError('Restbus clock cannot move backwards')
        releases = len(self.pending)
        for source in self.sources.values():
            if source.next_ns is not None and source.next_ns <= through_ns:
                releases += 1 + (through_ns - source.next_ns) // (source.route.interval_ns - source.route.jitter_ns)
        if releases > MAX_RELEASES:
            raise ValueError('Advance restbus clock in smaller admitted intervals')
        while True:
            cyclic = min((source.next_ns for source in self.sources.values()
                          if source.next_ns is not None), default=MAX_TIME)
            queued = self.pending[0][0] if self.pending else MAX_TIME
            due = min(cyclic, queued)
            if due > through_ns or due == MAX_TIME:
                break
            if due > self.can.now_ns:
                yield from self.can.advance(due - 1)
            for key, source in sorted(self.sources.items()):
                if source.next_ns != due:
                    continue
                route = source.route
                yield self.can.submit(route.bus, route.owner, source.frame, due,
                                      min(due + route.deadline_ns, MAX_TIME))
                # Jitter changes successive release intervals with a positive lower bound.
                next_ns = due + route.interval_ns + self.random.randint(-route.jitter_ns, route.jitter_ns)
                source.next_ns = next_ns if next_ns < MAX_TIME else None
            while self.pending and self.pending[0][0] == due:
                _, _, key, owner, frame, deadline = heappop(self.pending)
                yield self.can.submit(key[0], owner, frame, due, min(due + deadline, MAX_TIME))
            yield from self.can.advance(due)
        yield from self.can.advance(through_ns)
