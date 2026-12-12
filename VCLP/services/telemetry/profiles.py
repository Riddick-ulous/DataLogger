"""Experimental host profile admission over the authoritative acquisition owner."""

from uuid import uuid4


class Profiles:
    def __init__(self, owner, routes):
        self.owner, self.routes = owner, routes
        self.streams = {}

    def attach(self, token, objects, interval_ns):
        if (not isinstance(objects, list) or not 1 <= len(objects) <= 16
                or any(not isinstance(key, str) or key not in self.routes for key in objects)
                or len(set(objects)) != len(objects) or type(interval_ns) is not int
                or not 0 <= interval_ns <= 10_000_000_000):
            raise ValueError('Invalid telemetry profile')
        profile = tuple(sorted(objects)), interval_ns
        if any(state[0] == profile and other in self.owner.sessions for other, state in self.streams.items()):
            raise ValueError('Telemetry profile already has an active stream')
        principal, _, routes = self.owner.sessions[token]
        current = sum(len(session[2]) for session in self.owner.sessions.values())
        if routes or current + len(objects) > self.owner.max_slots:
            raise ValueError('Telemetry requires independently admitted delivery slots')
        if not all(self.owner.authorize(principal, 'subscribe', self.routes[key]) for key in objects):
            raise PermissionError('Telemetry profile access denied')
        for key in profile[0]:
            self.owner.subscribe(token, self.routes[key], interval_ns=interval_ns, depth=16)
        stream = str(uuid4())
        self.streams[token] = profile, stream
        return {'stream': stream, 'objects': profile[0], 'interval_ns': interval_ns}

    def poll(self, token, now):
        profile, stream = self.streams[token]
        return {'stream': stream, 'observations': {
            key: {'samples': [row for _, row in rows], 'dropped': drops}
            for key in profile[0]
            for rows, drops in (self.owner.drain(token, self.routes[key], now_ns=now),)}}
