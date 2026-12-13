"""Static host CAN gateway rules with loop admission and forwarding limits."""
from dataclasses import dataclass, replace

from core.can.frame import CanFrame


@dataclass(frozen=True)
class Route:
    source: int
    destination: int
    identifier: int
    extended: bool
    mapped_identifier: int
    owner: str
    interval_ns: int
    budget_ns: int


class Gateway:
    def __init__(self, transport, routes):
        if len(routes) > 64:
            raise ValueError('Gateway route capacity exceeded')
        self.transport = transport
        self.rules = {}
        graph = [set() for _ in transport.buses]
        for rule in routes:
            source = CanFrame(rule.identifier, b'', 0, rule.extended)
            target = replace(source, identifier=rule.mapped_identifier)
            if (not 0 <= rule.source < len(graph) or rule.source == rule.destination
                    or type(rule.interval_ns) is not int or type(rule.budget_ns) is not int
                    or not 1 <= rule.interval_ns < 2**64 or not 1 <= rule.budget_ns < 2**64):
                raise ValueError('Invalid gateway route')
            transport.admit(rule.destination, rule.owner, target)
            key = rule.source, rule.identifier, rule.extended
            matches = self.rules.setdefault(key, {})
            if rule.destination in matches:
                raise ValueError('Duplicate gateway destination')
            matches[rule.destination] = rule
            graph[rule.source].add(rule.destination)
        remaining = set(range(len(graph)))
        while remaining:
            sinks = {bus for bus in remaining if not graph[bus] & remaining}
            if not sinks:
                raise ValueError('Gateway bus cycle')
            remaining -= sinks
        self.next_ns = {}
        self.rate_limited = 0

    def forward(self, bus, frame):
        """Forward a verified RX at the transport's current completion time."""
        now = self.transport.now_ns
        for rule in self.rules.get((bus, frame.identifier, frame.extended), {}).values():
            if now < self.next_ns.get(rule, 0):
                self.rate_limited += 1
                continue
            self.next_ns[rule] = now + rule.interval_ns
            yield self.transport.submit(rule.destination, rule.owner,
                                        replace(frame, identifier=rule.mapped_identifier),
                                        now, now + rule.budget_ns)
