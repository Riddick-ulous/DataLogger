"""Owner-thread delivery of committed observations to admitted host sessions."""
from collections import defaultdict, deque
from dataclasses import dataclass, field
from threading import get_ident


@dataclass
class Delivery:
    depth: int
    interval_ns: int
    queue: deque = field(default_factory=deque)
    next_ns: int = 0
    dropped: int = 0


class AcquisitionManager:
    """Consumes already exported observations. All calls use the service owner."""
    def __init__(self, incarnation, sources, authorize, *, max_sessions=16,
                 max_slots=256, max_depth=64, max_queue_cells=None):
        if any(type(n) is not int or n < 1 for n in (max_sessions, max_slots, max_depth)):
            raise ValueError("invalid acquisition capacities")
        self.incarnation, self.sources, self.authorize = incarnation, frozenset(sources), authorize
        self.max_sessions, self.max_slots, self.max_depth = max_sessions, max_slots, max_depth
        self.max_queue_cells = max_slots * max_depth if max_queue_cells is None else max_queue_cells
        if type(self.max_queue_cells) is not int or self.max_queue_cells < 1:
            raise ValueError("invalid acquisition queue capacity")
        self.used_slots = self.used_queue_cells = 0
        self.sessions, self.routes = {}, defaultdict(set)
        self.observed = defaultdict(int)
        self.owner = get_ident()

    def _owner(self):
        if self.owner != get_ident():
            raise RuntimeError("acquisition requires its service owner")

    def open(self, principal, *, expires_ns, now_ns):
        self._owner()
        self.expire(now_ns)
        if not self.authorize(principal, "open", "measurement"):
            raise PermissionError("measurement session denied")
        if expires_ns <= now_ns or len(self.sessions) >= self.max_sessions:
            raise ValueError("measurement lease or session limit")
        token = object()
        self.sessions[token] = (principal, expires_ns, {})
        return token

    def subscribe(self, token, source, *, interval_ns, depth):
        self.subscribe_many(token, ((source, interval_ns, depth),))

    def subscribe_many(self, token, selections):
        """Reserve deliveries as one profile before changing routing state."""
        self._owner()
        principal, _, routes = self.sessions[token]
        pending = {}
        cells = 0
        for source, interval_ns, depth in selections:
            if source not in self.sources or not self.authorize(principal, "subscribe", source):
                raise PermissionError("measurement source denied")
            if (type(interval_ns) is not int or interval_ns < 0 or
                    type(depth) is not int or not 1 <= depth <= self.max_depth):
                raise ValueError("subscription profile not admitted")
            if source in routes or source in pending or self.used_slots + len(pending) >= self.max_slots:
                raise ValueError("subscription already exists or limit reached")
            cells += depth
            if self.used_queue_cells + cells > self.max_queue_cells:
                raise ValueError("acquisition queue capacity exhausted")
            pending[source] = Delivery(depth, interval_ns)
        routes.update(pending)
        for source in pending:
            self.routes[source].add(token)
        self.used_slots += len(pending)
        self.used_queue_cells += cells

    def publish(self, incarnation, source, source_ns, value, *, now_ns):
        self._owner()
        if incarnation != self.incarnation or source not in self.sources:
            return False
        self.expire(now_ns)
        self.observed[source] += 1
        for token in self.routes.get(source, ()):
            delivery = self.sessions[token][2][source]
            if now_ns < delivery.next_ns:
                continue
            delivery.next_ns = now_ns + delivery.interval_ns
            if len(delivery.queue) >= delivery.depth:
                delivery.dropped += 1
            else:
                delivery.queue.append((source_ns, value))
        return True

    def unsubscribe(self, token, source):
        """Release one admitted route; used to roll back a failed source adapter update."""
        self._owner()
        _, _, routes = self.sessions[token]
        delivery = routes.pop(source, None)
        if delivery is None:
            return False
        self.routes[source].discard(token)
        self.used_slots -= 1
        self.used_queue_cells -= delivery.depth
        return True

    def invalidate_source(self, source):
        """Discard queued samples at a source boundary, preserving local leases."""
        self._owner()
        if source not in self.sources:
            raise ValueError("unadmitted measurement source")
        for token in self.routes.get(source, ()):
            delivery = self.sessions[token][2][source]
            delivery.queue.clear()
            delivery.next_ns = 0

    def drain(self, token, source, *, now_ns):
        self._owner()
        self.expire(now_ns)
        delivery = self.sessions[token][2][source]
        result = tuple(delivery.queue), delivery.dropped
        delivery.queue.clear()
        delivery.dropped = 0
        return result

    def admitted(self, token, source, incarnation, *, now_ns):
        self._owner()
        self.expire(now_ns)
        session = self.sessions.get(token)
        return incarnation == self.incarnation and session is not None and source in session[2]

    def renew(self, token, *, expires_ns, now_ns):
        self._owner()
        self.expire(now_ns)
        principal, _, routes = self.sessions[token]
        if expires_ns <= now_ns:
            raise ValueError("measurement lease already expired")
        if not self.authorize(principal, "open", "measurement"):
            self.close(token)
            raise PermissionError("measurement lease renewal denied")
        self.sessions[token] = (principal, expires_ns, routes)

    def close(self, token):
        self._owner()
        _, _, routes = self.sessions.pop(token)
        self.used_slots -= len(routes)
        self.used_queue_cells -= sum(delivery.depth for delivery in routes.values())
        for source in routes:
            self.routes[source].remove(token)

    def expire(self, now_ns):
        self._owner()
        for token, (_, deadline, _) in tuple(self.sessions.items()):
            if deadline <= now_ns:
                self.close(token)

    def retire(self, incarnation):
        self._owner()
        if incarnation == self.incarnation:
            raise ValueError("replacement source must have a new incarnation")
        for token in tuple(self.sessions):
            self.close(token)
        self.incarnation = incarnation
        self.observed.clear()
