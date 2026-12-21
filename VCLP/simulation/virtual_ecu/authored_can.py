"""Connect admitted authored native TX requests to the existing Virtual CAN bus."""
from simulation.transports.virtual_can import VirtualCan
from simulation.virtual_ecu.reference_native import NativeRequest


class AuthoredCan:
    def __init__(self, seed, profiles, routes, *, restbus_owners=None):
        self.routes = {(route['bus'], route['identifier'], bool(route['flags'] & 1)): route['task']
                       for route in routes}
        self.tasks = {route['task']: 1 + route['bus'] // 2 for route in routes}
        external = dict(restbus_owners or {})
        if self.routes.keys() & external.keys() or any(
                not isinstance(owner, str) or not owner.startswith('restbus:') for owner in external.values()):
            raise ValueError('Restbus ownership conflicts with the authored CAN project')
        self.bus = VirtualCan(seed, profiles, {route: str(task) for route, task in self.routes.items()} | external)
        self.identity = {}
        self.fences = {}

    def sync(self, participants):
        """Fence queued traffic when a task's deployed process or boot is replaced."""
        events = []
        incarnations = {node: (owner.boot, owner.deployment_generation()) for node, owner in participants.items()}
        for task, node in self.tasks.items():
            current = incarnations.get(node)
            if task in self.identity and self.identity[task] == current:
                continue
            self.identity[task] = current
            fence = self.fences.get(task, 0) + 1
            self.fences[task] = fence
            events.extend(self.bus.bind_generation(str(task), fence))
        for node, owner in participants.items():
            for bus in range((node - 1) * 2, node * 2):
                if owner.request(f'bus {bus} {int(self.bus.buses[bus].off)}') != 'bus 0':
                    raise RuntimeError('Authored native CAN controller boundary rejected')
        return tuple(events)

    def transfer(self, owner):
        """Drain native requests once at the SIL bus boundary."""
        head, *records = owner.request('tx-drain').split('|')
        if head != 'tx':
            raise RuntimeError('Authored CAN native drain failed')
        events = []
        for record in records:
            task, generation, raw = record.split(' ', 2)
            task, generation = int(task), int(generation)
            request = NativeRequest.parse(raw)
            key = request.bus, request.frame.identifier, request.frame.extended
            if (self.routes.get(key) != task or self.tasks.get(task) != owner.node
                    or self.identity.get(task) != (owner.boot, generation) or request.generation != 1):
                raise RuntimeError('Authored CAN request violates the admitted task or incarnation')
            events.append(self.bus.submit(request.bus, str(task), request.frame, request.earliest_ns,
                                          request.deadline_ns, priority=request.priority,
                                          application_request_id=request.request_id,
                                          generation=self.fences[task]))
        return tuple(events)

    def advance(self, now, participants):
        events = tuple(self.bus.advance(now))
        if any(event.state in ('BUS_OFF_ENTER', 'RECOVERED') and event.request is None for event in events):
            self.sync(participants)
        return events
