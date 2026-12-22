"""Bounded deterministic CAN TX and bus model using host logical nanoseconds."""
from collections import Counter
from dataclasses import dataclass, field
from hashlib import sha256

from core.can.frame import CanFrame


def _ceil(n, d):
    return (n + d - 1) // d


@dataclass(frozen=True)
class BusProfile:
    nominal_bps: int
    data_bps: int
    depth: int
    fd: bool = True
    loss_ppm: int = 0
    corruption_ppm: int = 0
    delay_ns: int = 0

    def __post_init__(self):
        if (any(type(n) is not int for n in (self.nominal_bps, self.data_bps, self.depth,
                                            self.loss_ppm, self.corruption_ppm, self.delay_ns))
                or not 1 <= self.nominal_bps <= self.data_bps <= 20_000_000
                or not 1 <= self.depth <= 256 or type(self.fd) is not bool
                or min(self.loss_ppm, self.corruption_ppm, self.delay_ns) < 0
                or self.loss_ppm + self.corruption_ppm > 1_000_000 or self.delay_ns >= 2**64):
            raise ValueError('Invalid virtual CAN profile')

    def duration(self, frame):
        extra = 20 if frame.extended else 0
        data = 8 * len(frame.payload)
        if not frame.fd:
            stuffed = 34 + extra + data
            return _ceil((stuffed + (stuffed - 1) // 4 + 13) * 10**9, self.nominal_bps)
        # Model allowances, including dynamic stuff budget, CRC, ACK and IFS.
        nominal = 35 + extra
        crc = 17 if len(frame.payload) <= 16 else 21
        fast = 8 + data + crc + _ceil(data + crc, 4)
        bitrate = self.data_bps if frame.brs else self.nominal_bps
        return _ceil(nominal * 10**9, self.nominal_bps) + _ceil(fast * 10**9, bitrate)


@dataclass(frozen=True)
class TxRequest:
    owner: str
    frame: CanFrame
    number: int
    requested_ns: int
    earliest_ns: int
    ready_ns: int
    deadline_ns: int
    priority: int
    application_request_id: int | None = None
    generation: int | None = None


@dataclass(frozen=True)
class Event:
    bus: int
    time_ns: int
    state: str
    request: TxRequest | None = None
    started_ns: int | None = None
    rx: str | None = None


@dataclass
class Bus:
    profile: BusProfile
    waiting: list = field(default_factory=list)
    in_flight: tuple | None = None
    off: bool = False
    counters: Counter = field(default_factory=Counter)
    high_water: int = 0
    occupied_ns: int = 0


@dataclass
class Periodic:
    bus: int
    owner: str
    frame: CanFrame
    next_ns: int
    interval_ns: int
    budget_ns: int


class VirtualCan:
    """One bounded queue per bus, with streamable dispositions and diagnostics."""

    def __init__(self, seed, profiles, owners):
        if (type(seed) is not int or not 0 <= seed < 2**64 or not 1 <= len(profiles) <= 8
                or not all(isinstance(item, BusProfile) for item in profiles) or len(owners) > 1024):
            raise ValueError('Invalid virtual CAN configuration')
        self.seed = seed
        self.buses = tuple(Bus(profile) for profile in profiles)
        self.owners = dict(owners)
        for (bus, identifier, extended), owner in self.owners.items():
            self._bus(bus)
            CanFrame(identifier, b'', 0, extended)
            if not isinstance(owner, str) or not owner:
                raise ValueError('CAN TX owner required')
        self.now_ns = self.serial = 0
        self.periodic = {}
        self.faults = []
        self.generations = {}

    def _bus(self, bus):
        if type(bus) is not int or not 0 <= bus < len(self.buses):
            raise ValueError('Unknown logical CAN bus')
        return self.buses[bus]

    def admit(self, bus, owner, frame):
        state = self._bus(bus)
        if not isinstance(frame, CanFrame):
            raise ValueError('CAN TX requires a validated frame')
        if self.owners.get((bus, frame.identifier, frame.extended)) != owner or not owner:
            raise PermissionError('CAN TX ownership denied')
        if frame.fd and not state.profile.fd:
            raise ValueError('CAN FD disabled on this logical bus')
        return state

    def bind_generation(self, owner, generation):
        if (owner not in self.owners.values() or type(generation) is not int
                or not self.generations.get(owner, 0) < generation <= 0xffffffff):
            raise ValueError('Invalid native CAN TX generation')
        self.generations[owner] = generation
        revoked = []
        for index, bus in enumerate(self.buses):
            for req in tuple(bus.waiting):
                if req.owner == owner and req.generation != generation:
                    bus.waiting.remove(req)
                    revoked.append(self._event(index, 'STALE', req))
            # Controller work already in flight is never rolled back.
        return tuple(revoked)

    def submit(self, bus, owner, frame, earliest_ns, deadline_ns, *, priority=0,
               application_request_id=None, generation=None):
        state = self.admit(bus, owner, frame)
        if (any(type(n) is not int for n in (earliest_ns, deadline_ns, priority))
                or not 0 <= earliest_ns <= deadline_ns < 2**64 or not 0 <= priority <= 255):
            raise ValueError('Invalid CAN TX time or priority')
        if application_request_id is not None and (
                type(application_request_id) is not int or not 0 <= application_request_id <= 0xffffffff):
            raise ValueError('Invalid application request identity')
        if self.serial == 0xffffffff:
            raise ValueError('CAN TX request identity exhausted')
        self.serial += 1
        request = TxRequest(owner, frame, self.serial, self.now_ns, earliest_ns,
                            max(earliest_ns, self.now_ns) + state.profile.delay_ns, deadline_ns, priority,
                            application_request_id, generation)
        if generation != self.generations.get(owner):
            return self._event(bus, 'STALE', request)
        if state.off:
            return self._event(bus, 'BUS_OFF', request)
        if request.ready_ns + state.profile.duration(frame) > deadline_ns:
            return self._event(bus, 'EXPIRED', request)
        occupancy = len(state.waiting) + int(state.in_flight is not None)
        if occupancy >= state.profile.depth:
            return self._event(bus, 'DROPPED', request)
        state.waiting.append(request)
        state.high_water = max(state.high_water, occupancy + 1)
        return self._event(bus, 'QUEUED', request)

    def cyclic(self, bus, owner, frame, *, first_ns, interval_ns, budget_ns):
        self.admit(bus, owner, frame)
        key = bus, frame.identifier, frame.extended
        if (key in self.periodic or len(self.periodic) >= 64
                or any(type(n) is not int for n in (first_ns, interval_ns, budget_ns))
                or not self.now_ns <= first_ns < 2**64 or not 0 < budget_ns <= interval_ns < 2**64 or first_ns + budget_ns >= 2**64):
            raise ValueError('Invalid periodic CAN TX profile')
        self.periodic[key] = Periodic(bus, owner, frame, first_ns, interval_ns, budget_ns)

    def schedule_bus_state(self, bus, time_ns, *, off):
        self._bus(bus)
        if (type(time_ns) is not int or not self.now_ns <= time_ns < 2**64
                or type(off) is not bool or len(self.faults) >= 64
                or any(when == time_ns and lane == bus for when, lane, _ in self.faults)):
            raise ValueError('Invalid scheduled CAN bus state')
        self.faults.append((time_ns, bus, off))
        self.faults.sort()

    def _event(self, bus, state, request=None, started_ns=None, rx=None):
        self.buses[bus].counters[state] += 1
        if rx:
            self.buses[bus].counters[rx] += 1
        return Event(bus, self.now_ns, state, request, started_ns, rx)

    def _receive(self, bus, request):
        profile = self.buses[bus].profile
        raw = sha256(f'{self.seed}:{bus}:{request.number}'.encode()).digest()
        draw = int.from_bytes(raw[:8], 'big') % 1_000_000
        if draw < profile.loss_ppm:
            return 'RX_LOST'
        if draw < profile.loss_ppm + profile.corruption_ppm:
            return 'RX_CORRUPTED'
        return 'RX_DELIVERED'

    def _next(self):
        times = [rule.next_ns for rule in self.periodic.values()]
        times.extend(item[0] for item in self.faults)
        for bus in self.buses:
            if bus.in_flight:
                times.append(bus.in_flight[0])
            elif bus.waiting:
                times.append(max(self.now_ns, min(req.ready_ns for req in bus.waiting)))
            if bus.waiting:
                times.append(min(req.deadline_ns for req in bus.waiting))
        return min(times, default=None)

    def advance(self, through_ns):
        """Iterate all dispositions in logical order; no retained trace buffer."""
        if type(through_ns) is not int or not self.now_ns <= through_ns < 2**64:
            raise ValueError('CAN clock cannot move backwards')
        releases = sum(1 + (through_ns - rule.next_ns) // rule.interval_ns
                       for rule in self.periodic.values() if through_ns >= rule.next_ns)
        if releases > 16_384:
            raise ValueError('Advance CAN clock in smaller admitted intervals')
        while (due := self._next()) is not None and due <= through_ns:
            self.now_ns = due
            while self.faults and self.faults[0][0] == due:
                _, index, off = self.faults.pop(0)
                bus = self.buses[index]
                if bus.off == off:
                    continue
                bus.off = off
                yield self._event(index, 'BUS_OFF_ENTER' if off else 'RECOVERED')
                if bus.in_flight:
                    _, started, request = bus.in_flight
                    bus.in_flight = None
                    bus.occupied_ns += due - started
                    yield self._event(index, 'BUS_OFF', request, started)
                while bus.waiting:
                    yield self._event(index, 'BUS_OFF', bus.waiting.pop(0))
            for index, bus in enumerate(self.buses):
                if bus.in_flight and bus.in_flight[0] == due:
                    _, started, request = bus.in_flight
                    bus.in_flight = None
                    bus.occupied_ns += due - started
                    rx = ('RX_STALE' if request.generation != self.generations.get(request.owner)
                          else self._receive(index, request))
                    yield self._event(index, 'SENT', request, started, rx)
            for _, rule in sorted(self.periodic.items()):
                if rule.next_ns == due:
                    rule.next_ns += rule.interval_ns
                    yield self.submit(rule.bus, rule.owner, rule.frame, due, min(due + rule.budget_ns, 2**64 - 1))
            for index, bus in enumerate(self.buses):
                for request in tuple(bus.waiting):
                    if request.deadline_ns <= due:
                        bus.waiting.remove(request)
                        yield self._event(index, 'EXPIRED', request)
                if bus.in_flight or bus.off:
                    continue
                ready = [req for req in bus.waiting if req.ready_ns <= due]
                for request in sorted(ready, key=lambda req: (req.frame.arbitration, req.priority, req.number)):
                    bus.waiting.remove(request)
                    end = due + bus.profile.duration(request.frame)
                    if end <= request.deadline_ns:
                        bus.in_flight = end, due, request
                        break
                    yield self._event(index, 'EXPIRED', request)
        self.now_ns = through_ns

    def diagnostics(self):
        snapshots = []
        for index, bus in enumerate(self.buses):
            elapsed = self.now_ns - bus.in_flight[1] if bus.in_flight else 0
            occupied = bus.occupied_ns + elapsed
            snapshots.append(dict(bus=index, off=bus.off, depth=bus.profile.depth,
                                  queued=len(bus.waiting), transmitting=bus.in_flight is not None,
                                  high_water=bus.high_water, outcomes=dict(bus.counters), occupied_ns=occupied,
                                  utilization_ppm=occupied * 1_000_000 // self.now_ns if self.now_ns else None))
        return tuple(snapshots)
