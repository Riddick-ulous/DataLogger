"""Experimental host profile admission over the authoritative acquisition owner."""

from uuid import uuid4


class Profiles:
    def __init__(self, owner, routes, *, max_streams=16, max_channels=16):
        self.owner, self.routes = owner, routes
        self.max_streams, self.max_channels = max_streams, max_channels
        self.streams = {}

    def attach(self, token, objects, interval_ns):
        if (not isinstance(objects, list) or not 1 <= len(objects) <= self.max_channels
                or any(not isinstance(key, str) or key not in self.routes for key in objects)
                or len(set(objects)) != len(objects) or type(interval_ns) is not int
                or not 0 <= interval_ns <= 10_000_000_000):
            raise ValueError('Invalid telemetry profile')
        if sum(other in self.owner.sessions for other in self.streams) >= self.max_streams:
            raise ValueError('Telemetry stream budget exhausted')
        profile = tuple(sorted(objects)), interval_ns
        if any(state[0] == profile and other in self.owner.sessions for other, state in self.streams.items()):
            raise ValueError('Telemetry profile already has an active stream')
        if self.owner.sessions[token][2]:
            raise ValueError('Telemetry requires independently admitted delivery slots')
        self.owner.subscribe_many(token, ((self.routes[key], interval_ns, 16) for key in profile[0]))
        stream = str(uuid4())
        self.streams[token] = profile, stream
        return {'stream': stream, 'objects': profile[0], 'interval_ns': interval_ns}

    def poll(self, token, now):
        profile, stream = self.streams[token]
        return {'stream': stream, 'observations': {
            key: {'samples': [row for _, row in rows], 'dropped': drops}
            for key in profile[0]
            for rows, drops in (self.owner.drain(token, self.routes[key], now_ns=now),)}}

    def detach(self, token):
        """Release an attached profile when a downstream native-source update fails."""
        state = self.streams.pop(token, None)
        if state is None:
            return False
        for key in state[0][0]:
            self.owner.unsubscribe(token, self.routes[key])
        return True
